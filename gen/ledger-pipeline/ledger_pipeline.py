"""Ledger pipeline: record extraction passes, detect discrepancies, model the ledger."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys

LEDGER_TABLES = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
                 "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join", "claim_veto",
                 "party", "party_member")


@dataclasses.dataclass(eq=True)
class LedgerBuild:
    model: object
    batches: list
    runs_added: int
    observations_added: int
    open: int
    accepted: int
    resolved: int
    open_by_kind: dict
    parties: int
    fact_claims: list = dataclasses.field(default_factory=list)
    current: dict = dataclasses.field(default_factory=dict)
    corrections: list = dataclasses.field(default_factory=list)


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def output_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _members(observations):
    parent = {}
    order = []

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    key_first = {}
    for o in observations:
        cid = _get(o, "claim_id")
        if cid is None:
            continue
        if cid not in parent:
            parent[cid] = cid
            order.append(cid)
        key = _get(o, "claim_key")
        if key in key_first:
            a, b = find(key_first[key]), find(cid)
            if a != b:
                parent[b] = a
        else:
            key_first[key] = cid
    sets = {}
    result = []
    for cid in order:
        root = find(cid)
        if root not in sets:
            sets[root] = []
            result.append(sets[root])
        sets[root].append(cid)
    return result


def record_and_detect(extractions, current, *, ledger_dir, model_name, now, reserved=(), match_model=None,
                      call=None, cache_dir=None, participants=(), entities=(), tables=(), said=None,
                      correct=None, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    ci = _load("claim-identity", repo_root)
    cm = _load("claim-matcher", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    lm = _load("ledger-modeler", repo_root)
    pr = _load("party-resolver", repo_root)
    cc = _load("cross-checker", repo_root)
    kw = {} if call is None else {"call": call}

    # Step 1
    before = fl.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    # Step 2
    runs, observations = [], []
    runs_added = observations_added = 0
    extraction_obs_ids = []
    for ex in extractions:
        source_id = ex["source_id"]
        facts = ex["facts"]
        digest = output_digest(facts)
        rid = fl.run_id(source_id, current[source_id], model_name, ex["prompt_version"], ex["pass_no"], digest)
        runs.append({"run_id": rid, "kind": "extract", "source_id": source_id,
                     "content_hash": current[source_id], "model": model_name,
                     "prompt_version": ex["prompt_version"], "pass_no": ex["pass_no"],
                     "output_digest": digest, "started_at": now})
        if rid not in seen_runs:
            seen_runs.add(rid)
            runs_added += 1
        oids = []
        for fact, message_id in facts:
            oid = fl.observation_id(rid, fact)
            observations.append({"observation_id": oid, "run_id": rid, "claim_key": fl.claim_key(fact),
                                 "fact": fact, "message_id": message_id})
            oids.append(oid)
            if oid not in seen_obs:
                seen_obs.add(oid)
                observations_added += 1
        extraction_obs_ids.append(oids)

    # Step 3
    fl.append(ledger_dir, runs, observations, [])
    ledger = fl.read(ledger_dir)

    # Step 3a
    ids = ci.assign(ledger, ledger_dir, repo_root=repo_root)
    id_map = _get(ids, "ids")
    key_map = _get(ids, "keys")
    new_obs = []
    for o in _get(ledger, "observations"):
        d = dict(o)
        cid = id_map[d["observation_id"]]
        d["claim_key"] = key_map[cid]
        d["claim_id"] = cid
        new_obs.append(d)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=new_obs, events=_get(ledger, "events"))

    # Step 3b
    if correct is not None:
        applied = correct(ledger)
        ledger = fl.Ledger(runs=_get(applied, "runs"), observations=_get(applied, "observations"),
                           events=_get(ledger, "events"))
        notes = _get(applied, "notes")
        disputes = _get(applied, "disputes")
        statuses = _get(applied, "statuses")
    else:
        notes, disputes, statuses = {}, [], []

    # Step 4
    vetoes = []
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir, vetoes=vetoes,
                              repo_root=repo_root, **kw)
    m_obs = _get(matched, "observations")
    groups = ci.name_groups(_members(m_obs), ledger_dir, now=now, repo_root=repo_root)
    grouped = []
    for o in m_obs:
        d = dict(o)
        cid = d.get("claim_id")
        d["group_id"] = None if cid is None else groups[cid]
        grouped.append(d)
    matched = fl.Ledger(runs=_get(matched, "runs"), observations=grouped, events=_get(matched, "events"))

    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **kw)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **kw)
    party = pr.resolve_parties(participants, entities, tables, model=match_model, cache_dir=cache_dir,
                               reserved=list(reserved) + list(lm.FIXED), repo_root=repo_root, **kw)
    party_list = _get(party, "parties")

    ref_party = {}
    names = {}
    for p in party_list:
        pid = _get(p, "party_id")
        names[pid] = _get(p, "name")
        for m in _get(p, "members"):
            if _get(m, "member_kind") == "participant":
                ref_party.setdefault(_get(m, "member_ref"), pid)

    if said is None:
        said_by_party = None
    else:
        said_by_party = {}
        for sid, entries in said.items():
            out = {}
            for mid, entry in entries.items():
                if len(entry) > 2:
                    out[mid] = [entry[0], entry[1], ref_party.get(entry[2])]
                else:
                    out[mid] = list(entry)
            said_by_party[sid] = out

    detection = dd.detect(matched, current, now=now, contradictions=pairs, judgments=judgments,
                          said=said_by_party, names=names, closing_notes=notes, disputes=disputes,
                          repo_root=repo_root)

    # Step 4a
    run_by_id = {_get(r, "run_id"): r for r in _get(matched, "runs")}
    quotes = {}
    for o in grouped:
        key = o["claim_key"]
        if key in quotes:
            continue
        run = run_by_id.get(o["run_id"])
        if run is None:
            continue
        if _get(run, "content_hash") != current.get(_get(run, "source_id")):
            continue
        quotes[key] = o["fact"]["evidence"]["quote"]
    findings = cc.find_cross_source(_get(detection, "claims"), tables, party_list, model=match_model,
                                    cache_dir=cache_dir, quotes=quotes, repo_root=repo_root, **kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs, cross_source=findings,
                              judgments=judgments, said=said_by_party, names=names, closing_notes=notes,
                              disputes=disputes, repo_root=repo_root)

    # Step 5
    new_events = _get(detection, "new_events")
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=_get(matched, "runs"), observations=grouped,
                      events=list(_get(matched, "events")) + list(new_events))

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=_get(ids, "joins"),
                                     vetoes=vetoes, repo_root=repo_root)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    by_kind = {}
    for d in _get(detection, "discrepancies"):
        status = _get(d, "status")
        if status in counts:
            counts[status] += 1
        if status == "open":
            kind = _get(d, "kind")
            by_kind[kind] = by_kind.get(kind, 0) + 1
    open_by_kind = {k: by_kind[k] for k in sorted(by_kind)}

    key_by_oid = {o["observation_id"]: o["claim_key"] for o in grouped}
    fact_claims = [[key_by_oid.get(oid) for oid in oids] for oids in extraction_obs_ids]

    events = final.events
    current_state = {}
    for c in _get(detection, "claims"):
        if _get(c, "kind") != "attribute" or not _get(c, "support"):
            continue
        key = _get(c, "claim_key")
        value = _get(c, "current_value")
        dids = {dd.discrepancy_id(k, key) for k in dd.VALUE_KINDS}
        latest = None
        for e in events:
            if _get(e, "action") == "resolved" and _get(e, "discrepancy_id") in dids:
                latest = e
        resolution = None
        if latest is not None and _get(latest, "value") == value:
            resolution = {"actor": _get(latest, "actor"), "at": _get(latest, "at"), "note": _get(latest, "note")}
        current_state[key] = [value, resolution]

    return LedgerBuild(model=model, batches=batches, runs_added=runs_added,
                       observations_added=observations_added, open=counts["open"],
                       accepted=counts["accepted"], resolved=counts["resolved"], open_by_kind=open_by_kind,
                       parties=len(party_list), fact_claims=fact_claims, current=current_state,
                       corrections=list(statuses))
