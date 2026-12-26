"""Ledger pipeline: record extraction passes, detect discrepancies, model the ledger."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys

LEDGER_TABLES = (
    "extraction_run",
    "observation",
    "claim",
    "claim_value",
    "discrepancy",
    "discrepancy_observation",
    "audit_event",
    "open_discrepancy",
    "claim_join",
    "claim_veto",
    "party",
    "party_member",
)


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
    fact_corrections: list = dataclasses.field(default_factory=list)


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None) or ""
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def output_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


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

    # Step 1
    before = fl.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    # Step 2
    runs = []
    observations = []
    runs_added = 0
    observations_added = 0
    pair_ids = []
    for ext in extractions:
        source_id = ext["source_id"]
        facts = ext["facts"]
        digest = output_digest(facts)
        content_hash = current[source_id]
        rid = fl.run_id(source_id, content_hash, model_name, ext["prompt_version"], ext["pass_no"], digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": model_name,
            "prompt_version": ext["prompt_version"],
            "pass_no": ext["pass_no"],
            "output_digest": digest,
            "started_at": now,
        })
        if rid not in seen_runs:
            seen_runs.add(rid)
            runs_added += 1
        ids_here = []
        for fact, message_id in facts:
            oid = fl.observation_id(rid, fact)
            observations.append({
                "observation_id": oid,
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": message_id,
            })
            if oid not in seen_obs:
                seen_obs.add(oid)
                observations_added += 1
            ids_here.append(oid)
        pair_ids.append(ids_here)

    # Step 3
    fl.append(ledger_dir, runs, observations, [])
    ledger = fl.read(ledger_dir)

    # Step 3a
    ids = ci.assign(ledger, ledger_dir, repo_root=repo_root)
    id_map = _get(ids, "ids")
    key_map = _get(ids, "keys")
    joins = _get(ids, "joins")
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
        notes = {}
        disputes = []
        statuses = []

    # Step 4
    kw = {"call": call} if call is not None else {}
    vetoes = []
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir, vetoes=vetoes,
                              repo_root=repo_root, **kw)
    m_runs = _get(matched, "runs")
    m_obs = _get(matched, "observations")
    m_events = _get(matched, "events")

    parent = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    order = []
    key_first = {}
    for o in m_obs:
        cid = o.get("claim_id")
        if cid is None:
            continue
        if cid not in parent:
            parent[cid] = cid
            order.append(cid)
        key = o["claim_key"]
        if key in key_first:
            union(key_first[key], cid)
        else:
            key_first[key] = cid
    sets = {}
    for cid in order:
        sets.setdefault(find(cid), []).append(cid)
    members = list(sets.values())
    groups = ci.name_groups(members, ledger_dir, now=now, repo_root=repo_root)

    grouped = []
    for o in m_obs:
        d = dict(o)
        cid = d.get("claim_id")
        d["group_id"] = groups[cid] if cid is not None else None
        grouped.append(d)
    matched = fl.Ledger(runs=m_runs, observations=grouped, events=m_events)

    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **kw)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **kw)
    party = pr.resolve_parties(participants, entities, tables, model=match_model, cache_dir=cache_dir,
                               reserved=list(reserved) + list(lm.FIXED), repo_root=repo_root, **kw)
    party_list = _get(party, "parties")

    member_party = {}
    names = {}
    for p in party_list:
        pid = _get(p, "party_id")
        names[pid] = _get(p, "name")
        for m in _get(p, "members"):
            if _get(m, "member_kind") == "participant":
                member_party.setdefault(_get(m, "member_ref"), pid)
    said_by_party = {}
    for source_id, entries in (said or {}).items():
        out = {}
        for message_id, entry in entries.items():
            item = list(entry)
            if len(item) > 2:
                item[2] = member_party.get(item[2])
            out[message_id] = item
        said_by_party[source_id] = out

    detection = dd.detect(matched, current, now=now, contradictions=pairs, judgments=judgments,
                          said=said_by_party, names=names, closing_notes=notes, disputes=disputes,
                          repo_root=repo_root)

    # Step 4a
    run_by_id = {_get(r, "run_id"): r for r in m_runs}
    quotes = {}
    for o in grouped:
        run = run_by_id[o["run_id"]]
        if _get(run, "content_hash") == current.get(_get(run, "source_id")):
            key = o["claim_key"]
            if key not in quotes:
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
    final = fl.Ledger(runs=m_runs, observations=grouped, events=list(m_events) + list(new_events))

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=joins, vetoes=vetoes,
                                     repo_root=repo_root)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    open_kinds = {}
    for d in _get(detection, "discrepancies"):
        status = _get(d, "status")
        counts[status] += 1
        if status == "open":
            kind = _get(d, "kind")
            open_kinds[kind] = open_kinds.get(kind, 0) + 1
    open_by_kind = {k: open_kinds[k] for k in sorted(open_kinds)}

    obs_by_id = {o["observation_id"]: o for o in grouped}
    status_by_id = {_get(s, "correction_id"): s for s in statuses}
    fact_claims = []
    fact_corrections = []
    for ids_here in pair_ids:
        keys_row = []
        corr_row = []
        for oid in ids_here:
            o = obs_by_id[oid]
            keys_row.append(o["claim_key"])
            corr_id = o.get("correction_id")
            if corr_id is not None:
                row = status_by_id[corr_id]
                corr_row.append({
                    "correction_id": corr_id,
                    "actor": _get(row, "actor"),
                    "at": _get(row, "corrected_at"),
                    "value": o["fact"]["value"],
                })
            else:
                corr_row.append(None)
        fact_claims.append(keys_row)
        fact_corrections.append(corr_row)

    final_events = _get(final, "events")
    current_state = {}
    for c in _get(detection, "claims"):
        if _get(c, "kind") != "attribute" or _get(c, "support") == 0:
            continue
        key = _get(c, "claim_key")
        value = _get(c, "current_value")
        wanted = {dd.discrepancy_id(k, key) for k in dd.VALUE_KINDS}
        latest = None
        for e in final_events:
            if _get(e, "action") == "resolved" and _get(e, "discrepancy_id") in wanted:
                latest = e
        resolution = None
        if latest is not None and _get(latest, "value") == value:
            resolution = {"actor": _get(latest, "actor"), "at": _get(latest, "at"), "note": _get(latest, "note")}
        current_state[key] = [value, resolution]

    return LedgerBuild(
        model=model,
        batches=batches,
        runs_added=runs_added,
        observations_added=observations_added,
        open=counts["open"],
        accepted=counts["accepted"],
        resolved=counts["resolved"],
        open_by_kind=open_by_kind,
        parties=len(party_list),
        fact_claims=fact_claims,
        current=current_state,
        corrections=list(statuses),
        fact_corrections=fact_corrections,
    )
