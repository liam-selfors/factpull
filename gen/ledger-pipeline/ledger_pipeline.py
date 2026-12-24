"""Ledger pipeline: record extraction passes, detect discrepancies, model the ledger."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys

LEDGER_TABLES = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
                 "discrepancy_observation", "audit_event", "open_discrepancy", "claim_join",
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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = os.path.dirname(os.path.realpath(__file__))
    d = here
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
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
                      match_model=None, call=None, cache_dir=None, participants=(), entities=(),
                      tables=(), said=None, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    ci = _load("claim-identity", repo_root)
    cm = _load("claim-matcher", repo_root)
    pr = _load("party-resolver", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    cc = _load("cross-checker", repo_root)
    lm = _load("ledger-modeler", repo_root)

    # Step 1
    before = fl.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    # Step 2
    runs = []
    observations = []
    extraction_obs_ids = []
    runs_added = 0
    observations_added = 0
    for ex in extractions:
        source_id = ex["source_id"]
        facts = ex["facts"]
        digest = output_digest(facts)
        rid = fl.run_id(source_id, current[source_id], model_name, ex["prompt_version"],
                        ex["pass_no"], digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": current[source_id],
            "model": model_name,
            "prompt_version": ex["prompt_version"],
            "pass_no": ex["pass_no"],
            "output_digest": digest,
            "started_at": now,
        })
        if rid not in seen_runs:
            seen_runs.add(rid)
            runs_added += 1
        oids = []
        for fact, message_id in facts:
            oid = fl.observation_id(rid, fact)
            observations.append({
                "observation_id": oid,
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": message_id,
            })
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
    ids_map = _get(ids, "ids")
    keys = _get(ids, "keys")
    joins = _get(ids, "joins")
    new_obs = []
    for o in _get(ledger, "observations"):
        d = dict(o)
        cid = ids_map[d["observation_id"]]
        d["claim_key"] = keys[cid]
        d["claim_id"] = cid
        new_obs.append(d)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=new_obs,
                       events=_get(ledger, "events"))

    # Step 4
    kw = {"call": call} if call is not None else {}
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir,
                              repo_root=repo_root, **kw)
    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **kw)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **kw)
    party = pr.resolve_parties(participants, entities, tables, model=match_model,
                               cache_dir=cache_dir,
                               reserved=list(reserved) + list(lm.FIXED),
                               repo_root=repo_root, **kw)
    party_list = _get(party, "parties")

    participant_party = {}
    for p in party_list:
        for m in _get(p, "members"):
            if _get(m, "member_kind") == "participant":
                participant_party.setdefault(_get(m, "member_ref"), _get(p, "party_id"))

    said_by_party = {}
    for src, msgs in (said or {}).items():
        out = {}
        for mid, entry in msgs.items():
            entry = list(entry)
            if len(entry) > 2:
                entry[2] = participant_party.get(entry[2])
            out[mid] = entry
        said_by_party[src] = out

    detection = dd.detect(matched, current, now=now, contradictions=pairs,
                          judgments=judgments, said=said_by_party, repo_root=repo_root)

    # Step 4a
    matched_runs = _get(matched, "runs")
    matched_obs = _get(matched, "observations")
    run_by_id = {_get(r, "run_id"): r for r in matched_runs}
    quotes = {}
    for o in matched_obs:
        run = run_by_id[_get(o, "run_id")]
        if _get(run, "content_hash") != current.get(_get(run, "source_id")):
            continue
        ck = _get(o, "claim_key")
        if ck not in quotes:
            quotes[ck] = _get(_get(_get(o, "fact"), "evidence"), "quote")
    findings = cc.find_cross_source(_get(detection, "claims"), tables, party_list,
                                    model=match_model, cache_dir=cache_dir, quotes=quotes,
                                    repo_root=repo_root, **kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs,
                              cross_source=findings, judgments=judgments,
                              said=said_by_party, repo_root=repo_root)

    # Step 5
    new_events = list(_get(detection, "new_events"))
    fl.append(ledger_dir, [], [], new_events)
    events = list(_get(matched, "events")) + new_events
    final = fl.Ledger(runs=matched_runs, observations=matched_obs, events=events)

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=joins,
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

    obs_key = {_get(o, "observation_id"): _get(o, "claim_key") for o in matched_obs}
    fact_claims = [[obs_key[oid] for oid in oids] for oids in extraction_obs_ids]

    state = {}
    for c in _get(detection, "claims"):
        if _get(c, "kind") != "attribute" or _get(c, "support") == 0:
            continue
        ck = _get(c, "claim_key")
        value = _get(c, "current_value")
        did = dd.discrepancy_id("value_conflict", ck)
        latest = None
        for e in events:
            if _get(e, "discrepancy_id") == did and _get(e, "action") == "resolved":
                latest = e
        resolution = None
        if latest is not None and _get(latest, "value") == value:
            resolution = {"actor": _get(latest, "actor"), "at": _get(latest, "at"),
                          "note": _get(latest, "note")}
        state[ck] = [value, resolution]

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
        current=state,
    )
