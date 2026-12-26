"""Ledger pipeline: record extraction passes into the fact ledger, detect
discrepancies, write audit events and model the ledger tables."""

import collections
import dataclasses
import hashlib
import importlib.util
import json
import os
import sys

LEDGER_TABLES = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
                 "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join",
                 "claim_veto", "party", "party_member")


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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def output_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def record_and_detect(extractions, current, *, ledger_dir, model_name, now, reserved=(),
                      match_model=None, call=None, cache_dir=None, participants=(),
                      entities=(), tables=(), said=None, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    ci = _load("claim-identity", repo_root)
    cm = _load("claim-matcher", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    lm = _load("ledger-modeler", repo_root)
    pr = _load("party-resolver", repo_root)
    cc = _load("cross-checker", repo_root)

    call_kw = {} if call is None else {"call": call}

    # Step 1
    before = fl.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    # Step 2
    runs = []
    observations = []
    runs_added = 0
    observations_added = 0
    extraction_oids = []
    for ext in extractions:
        source_id = ext["source_id"]
        content_hash = current[source_id]
        facts = ext["facts"]
        digest = output_digest(facts)
        rid = fl.run_id(source_id, content_hash, model_name, ext["prompt_version"],
                        ext["pass_no"], digest)
        runs.append({"run_id": rid, "kind": "extract", "source_id": source_id,
                     "content_hash": content_hash, "model": model_name,
                     "prompt_version": ext["prompt_version"], "pass_no": ext["pass_no"],
                     "output_digest": digest, "started_at": now})
        if rid not in seen_runs:
            runs_added += 1
            seen_runs.add(rid)
        oids = []
        for fact, message_id in facts:
            oid = fl.observation_id(rid, fact)
            observations.append({"observation_id": oid, "run_id": rid,
                                 "claim_key": fl.claim_key(fact), "fact": fact,
                                 "message_id": message_id})
            if oid not in seen_obs:
                observations_added += 1
                seen_obs.add(oid)
            oids.append(oid)
        extraction_oids.append(oids)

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
        cid = id_map[_get(o, "observation_id")]
        d["claim_key"] = key_map[cid]
        d["claim_id"] = cid
        new_obs.append(d)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=new_obs,
                       events=_get(ledger, "events"))

    # Step 4
    vetoes = []
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir,
                              vetoes=vetoes, repo_root=repo_root, **call_kw)
    m_obs = _get(matched, "observations")
    members_by_key = {}
    for o in m_obs:
        key = _get(o, "claim_key")
        lst = members_by_key.setdefault(key, [])
        cid = o.get("claim_id") if isinstance(o, dict) else getattr(o, "claim_id", None)
        if cid is not None and cid not in lst:
            lst.append(cid)
    members = [lst for lst in members_by_key.values() if lst]
    groups = ci.name_groups(members, ledger_dir, now=now, repo_root=repo_root)
    grouped_obs = []
    for o in m_obs:
        d = dict(o)
        cid = d.get("claim_id")
        d["group_id"] = None if cid is None else groups[cid]
        grouped_obs.append(d)
    matched = fl.Ledger(runs=_get(matched, "runs"), observations=grouped_obs,
                        events=_get(matched, "events"))

    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **call_kw)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **call_kw)
    party = pr.resolve_parties(participants, entities, tables, model=match_model,
                               cache_dir=cache_dir,
                               reserved=list(reserved) + list(lm.FIXED),
                               repo_root=repo_root, **call_kw)
    parties = _get(party, "parties")

    ref_party = {}
    names = {}
    for p in parties:
        pid = _get(p, "party_id")
        names[pid] = _get(p, "name")
        for m in _get(p, "members"):
            if _get(m, "member_kind") == "participant":
                ref_party.setdefault(_get(m, "member_ref"), pid)

    said_by_party = {}
    for sid, msgs in (said or {}).items():
        said_by_party[sid] = {
            mid: ([entry[0], entry[1], ref_party.get(entry[2])] if len(entry) > 2 else list(entry))
            for mid, entry in msgs.items()
        }

    detection = dd.detect(matched, current, now=now, contradictions=pairs,
                          judgments=judgments, said=said_by_party, names=names,
                          repo_root=repo_root)

    # Step 4a
    run_by_id = {_get(r, "run_id"): r for r in _get(matched, "runs")}
    quotes = {}
    for o in grouped_obs:
        run = run_by_id[o["run_id"]]
        if current.get(_get(run, "source_id")) == _get(run, "content_hash"):
            quotes.setdefault(o["claim_key"], o["fact"]["evidence"]["quote"])
    findings = cc.find_cross_source(_get(detection, "claims"), tables, parties,
                                    model=match_model, cache_dir=cache_dir, quotes=quotes,
                                    repo_root=repo_root, **call_kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs,
                              cross_source=findings, judgments=judgments,
                              said=said_by_party, names=names, repo_root=repo_root)

    # Step 5
    new_events = list(_get(detection, "new_events"))
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=_get(matched, "runs"), observations=grouped_obs,
                      events=list(_get(matched, "events")) + new_events)

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=joins,
                                     vetoes=vetoes, repo_root=repo_root)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    discrepancies = _get(detection, "discrepancies")
    statuses = collections.Counter(_get(d, "status") for d in discrepancies)
    open_kinds = collections.Counter(_get(d, "kind") for d in discrepancies
                                     if _get(d, "status") == "open")

    key_by_oid = {o["observation_id"]: o["claim_key"] for o in grouped_obs}
    fact_claims = [[key_by_oid[oid] for oid in oids] for oids in extraction_oids]

    events = final.events
    current_state = {}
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
            resolution = {"actor": _get(latest, "actor"), "at": _get(latest, "at"),
                          "note": _get(latest, "note")}
        current_state[key] = [value, resolution]

    return LedgerBuild(
        model=model,
        batches=batches,
        runs_added=runs_added,
        observations_added=observations_added,
        open=statuses.get("open", 0),
        accepted=statuses.get("accepted", 0),
        resolved=statuses.get("resolved", 0),
        open_by_kind={k: open_kinds[k] for k in sorted(open_kinds)},
        parties=len(parties),
        fact_claims=fact_claims,
        current=current_state,
    )
