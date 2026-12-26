"""Ledger pipeline: record extraction passes in the fact ledger, detect discrepancies, model the ledger."""

import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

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

_MODELER_FIXED = LEDGER_TABLES[:10]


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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    p = Path(os.path.abspath(__file__)).parent
    while True:
        if p.name == "gen":
            return p.parent
        if p.parent == p:
            return None
        p = p.parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = Path(repo_root) / "gen" / slug
    if not d.is_dir():
        d = _tool_root() / "gen" / slug
    path = (d / (name + ".py")).resolve()
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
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
        cid = o.get("claim_id")
        if cid is None:
            continue
        if cid not in parent:
            parent[cid] = cid
            order.append(cid)
        key = o["claim_key"]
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
                      repo_root="."):
    fl = _load("fact-ledger", repo_root)
    ci = _load("claim-identity", repo_root)
    cm = _load("claim-matcher", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    lm = _load("ledger-modeler", repo_root)
    pr = _load("party-resolver", repo_root)
    cc = _load("cross-checker", repo_root)
    ck = {} if call is None else {"call": call}

    # 1
    before = fl.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    # 2
    runs = []
    observations = []
    runs_added = 0
    observations_added = 0
    extraction_obs_ids = []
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
            ids_here.append(oid)
            if oid not in seen_obs:
                seen_obs.add(oid)
                observations_added += 1
        extraction_obs_ids.append(ids_here)

    # 3
    fl.append(ledger_dir, runs, observations, [])
    ledger = fl.read(ledger_dir)

    # 3a
    ids = ci.assign(ledger, ledger_dir, repo_root=repo_root)
    id_map = _get(ids, "ids")
    id_keys = _get(ids, "keys")
    joins = _get(ids, "joins")
    new_obs = []
    for o in _get(ledger, "observations"):
        d = dict(o)
        cid = id_map[d["observation_id"]]
        d["claim_key"] = id_keys[cid]
        d["claim_id"] = cid
        new_obs.append(d)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=new_obs, events=_get(ledger, "events"))

    # 4
    vetoes = []
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir, vetoes=vetoes,
                              repo_root=repo_root, **ck)
    m_runs = _get(matched, "runs")
    m_events = _get(matched, "events")
    m_obs = _get(matched, "observations")
    groups = ci.name_groups(_members(m_obs), ledger_dir, now=now, repo_root=repo_root)
    grouped = []
    for o in m_obs:
        d = dict(o)
        cid = d.get("claim_id")
        d["group_id"] = groups[cid] if cid is not None else None
        grouped.append(d)
    matched = fl.Ledger(runs=m_runs, observations=grouped, events=m_events)

    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **ck)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **ck)
    party = pr.resolve_parties(participants, entities, tables, model=match_model, cache_dir=cache_dir,
                               reserved=list(reserved) + list(_MODELER_FIXED), repo_root=repo_root, **ck)
    party_list = _get(party, "parties")

    member_party = {}
    names = {}
    for p in party_list:
        pid = _get(p, "party_id")
        names[pid] = _get(p, "name")
        for m in _get(p, "members"):
            if _get(m, "member_kind") == "participant":
                member_party.setdefault(_get(m, "member_ref"), pid)

    said_by_party = None
    if said is not None:
        said_by_party = {}
        for src, entries in said.items():
            out = {}
            for mid, entry in entries.items():
                entry = list(entry)
                if len(entry) > 2:
                    entry = entry[:2] + [member_party.get(entry[2])] + entry[3:]
                out[mid] = entry
            said_by_party[src] = out

    detection = dd.detect(matched, current, now=now, contradictions=pairs, judgments=judgments,
                          said=said_by_party, names=names, repo_root=repo_root)

    # 4a
    run_by_id = {_get(r, "run_id"): r for r in m_runs}
    quotes = {}
    for o in grouped:
        run = run_by_id[o["run_id"]]
        if _get(run, "content_hash") == current.get(_get(run, "source_id")):
            if o["claim_key"] not in quotes:
                quotes[o["claim_key"]] = o["fact"]["evidence"]["quote"]
    findings = cc.find_cross_source(_get(detection, "claims"), tables, party_list, model=match_model,
                                    cache_dir=cache_dir, quotes=quotes, repo_root=repo_root, **ck)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs, cross_source=findings,
                              judgments=judgments, said=said_by_party, names=names, repo_root=repo_root)

    # 5
    new_events = list(_get(detection, "new_events"))
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=m_runs, observations=grouped, events=list(m_events) + new_events)

    # 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=joins, vetoes=vetoes,
                                     repo_root=repo_root)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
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

    key_by_obs = {o["observation_id"]: o["claim_key"] for o in grouped}
    fact_claims = [[key_by_obs[oid] for oid in ids_here] for ids_here in extraction_obs_ids]

    current_state = {}
    events = final.events
    for c in _get(detection, "claims"):
        if _get(c, "kind") != "attribute" or _get(c, "support") == 0:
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
    )
