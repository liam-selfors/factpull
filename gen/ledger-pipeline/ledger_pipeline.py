"""Ledger pipeline: record extraction passes in the fact ledger, detect discrepancies, model the ledger."""

import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field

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


@dataclass(eq=True)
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
    fact_claims: list = field(default_factory=list)
    current: dict = field(default_factory=dict)
    corrections: list = field(default_factory=list)
    fact_corrections: list = field(default_factory=list)


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.abspath(os.path.join(d, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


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
    seen_runs = {_get(r, "run_id") if not isinstance(r, dict) else r["run_id"] for r in _get(before, "runs")}
    seen_obs = {o["observation_id"] for o in _get(before, "observations")}

    # Step 2
    runs = []
    observations = []
    pair_ids = []
    runs_added = 0
    observations_added = 0
    for ext in extractions:
        source_id = ext["source_id"]
        facts = ext["facts"]
        digest = output_digest(facts)
        rid = fl.run_id(source_id, current[source_id], model_name, ext["prompt_version"], ext["pass_no"], digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": current[source_id],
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
            ids_here.append(oid)
            if oid not in seen_obs:
                seen_obs.add(oid)
                observations_added += 1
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
        cid = id_map[o["observation_id"]]
        d = dict(o)
        d["claim_key"] = key_map[cid]
        d["claim_id"] = cid
        new_obs.append(d)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=new_obs, events=_get(ledger, "events"))

    # Step 3b
    notes = {}
    disputes = []
    statuses = []
    if correct is not None:
        applied = correct(ledger)
        ledger = fl.Ledger(runs=_get(applied, "runs"), observations=_get(applied, "observations"),
                           events=_get(ledger, "events"))
        notes = _get(applied, "notes")
        disputes = _get(applied, "disputes")
        statuses = _get(applied, "statuses")
    corrected_obs = {o["observation_id"]: o for o in _get(ledger, "observations")}

    # Step 4
    kw = {} if call is None else {"call": call}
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

    order = []
    key_first = {}
    for o in m_obs:
        cid = o.get("claim_id")
        if cid is None:
            continue
        if cid not in parent:
            parent[cid] = cid
            order.append(cid)
        k = o["claim_key"]
        if k in key_first:
            a, b = find(key_first[k]), find(cid)
            if a != b:
                parent[b] = a
        else:
            key_first[k] = cid
    sets = {}
    for cid in order:
        sets.setdefault(find(cid), []).append(cid)
    members = list(sets.values())
    groups = ci.name_groups(members, ledger_dir, now=now, repo_root=repo_root)

    grouped = []
    for o in m_obs:
        d = dict(o)
        cid = o.get("claim_id")
        d["group_id"] = None if cid is None else groups[cid]
        grouped.append(d)
    matched = fl.Ledger(runs=m_runs, observations=grouped, events=m_events)

    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **kw)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **kw)
    party = pr.resolve_parties(list(participants), list(entities), list(tables), model=match_model,
                               cache_dir=cache_dir, reserved=list(reserved) + list(lm.FIXED),
                               repo_root=repo_root, **kw)
    parties = _get(party, "parties")

    ref_party = {}
    names = {}
    for p in parties:
        pid = _get(p, "party_id")
        names[pid] = _get(p, "name")
        for m in _get(p, "members"):
            if _get(m, "member_kind") == "participant":
                ref_party[_get(m, "member_ref")] = pid
    said_by_party = {}
    for src, msgs in (said or {}).items():
        out = {}
        for mid, entry in msgs.items():
            if len(entry) > 2:
                out[mid] = [entry[0], entry[1], ref_party.get(entry[2])]
            else:
                out[mid] = list(entry)
        said_by_party[src] = out

    detection = dd.detect(matched, current, now=now, contradictions=pairs, judgments=judgments,
                          said=said_by_party, names=names, closing_notes=notes, disputes=disputes,
                          repo_root=repo_root)

    # Step 4a
    run_by_id = {r["run_id"]: r for r in m_runs}
    quotes = {}
    for o in grouped:
        run = run_by_id[o["run_id"]]
        if run["content_hash"] == current.get(run["source_id"]) and o["claim_key"] not in quotes:
            quotes[o["claim_key"]] = (o["fact"].get("evidence") or {}).get("quote")
    findings = cc.find_cross_source(_get(detection, "claims"), list(tables), parties, model=match_model,
                                    cache_dir=cache_dir, quotes=quotes, repo_root=repo_root, **kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs, cross_source=findings,
                              judgments=judgments, said=said_by_party, names=names, closing_notes=notes,
                              disputes=disputes, repo_root=repo_root)

    # Step 5
    new_events = list(_get(detection, "new_events"))
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=m_runs, observations=grouped, events=list(m_events) + new_events)

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=joins, vetoes=vetoes,
                                     repo_root=repo_root)
    pmodel = _get(party, "model")
    _get(model, "entity_types").extend(_get(pmodel, "entity_types"))
    _get(model, "relationships").extend(_get(pmodel, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    open_by_kind = {}
    for d in _get(detection, "discrepancies"):
        status = _get(d, "status")
        counts[status] = counts.get(status, 0) + 1
        if status == "open":
            kind = _get(d, "kind")
            open_by_kind[kind] = open_by_kind.get(kind, 0) + 1
    open_by_kind = {k: open_by_kind[k] for k in sorted(open_by_kind)}

    # fact_claims and fact_corrections
    matched_key = {o["observation_id"]: o["claim_key"] for o in grouped}
    status_rows = {}
    for row in statuses:
        status_rows.setdefault(_get(row, "correction_id"), row)
    fact_claims = []
    fact_corrections = []
    for ids_here in pair_ids:
        fact_claims.append([matched_key.get(oid) for oid in ids_here])
        fc = []
        for oid in ids_here:
            o = corrected_obs.get(oid)
            cid = None if o is None else o.get("correction_id")
            if cid is None:
                fc.append(None)
            else:
                row = status_rows[cid]
                fc.append({"correction_id": cid, "actor": _get(row, "actor"),
                           "at": _get(row, "corrected_at"), "value": o["fact"]["value"]})
        fact_corrections.append(fc)

    # current state
    events = final.events
    current_state = {}
    for c in _get(detection, "claims"):
        if _get(c, "kind") != "attribute" or _get(c, "support") <= 0:
            continue
        key = _get(c, "claim_key")
        value = _get(c, "current_value")
        dids = {dd.discrepancy_id(k, key) for k in dd.VALUE_KINDS}
        latest = None
        for e in events:
            if e["action"] == "resolved" and e["discrepancy_id"] in dids:
                latest = e
        resolution = None
        if latest is not None and latest["value"] == value:
            resolution = {"actor": latest["actor"], "at": latest["at"], "note": latest["note"]}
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
        parties=len(parties),
        fact_claims=fact_claims,
        current=current_state,
        corrections=list(statuses),
        fact_corrections=fact_corrections,
    )
