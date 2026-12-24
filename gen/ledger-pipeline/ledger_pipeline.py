"""Ledger pipeline: record extraction passes in the fact ledger, detect
discrepancies, write audit events and model the ledger tables."""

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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen":
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return os.path.dirname(p)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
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
    for extraction in extractions:
        source_id = extraction["source_id"]
        facts = extraction["facts"]
        digest = output_digest(facts)
        rid = fl.run_id(source_id, current[source_id], model_name,
                        extraction["prompt_version"], extraction["pass_no"], digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": current[source_id],
            "model": model_name,
            "prompt_version": extraction["prompt_version"],
            "pass_no": extraction["pass_no"],
            "output_digest": digest,
            "started_at": now,
        })
        if rid not in seen_runs:
            seen_runs.add(rid)
            runs_added += 1
        obs_ids = []
        for fact, message_id in facts:
            oid = fl.observation_id(rid, fact)
            observations.append({
                "observation_id": oid,
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": message_id,
            })
            obs_ids.append(oid)
            if oid not in seen_obs:
                seen_obs.add(oid)
                observations_added += 1
        extraction_obs_ids.append(obs_ids)

    # Step 3
    fl.append(ledger_dir, runs, observations, [])
    ledger = fl.read(ledger_dir)

    # Step 3a
    ids = ci.assign(ledger, ledger_dir, repo_root=repo_root)
    id_map = _get(ids, "ids")
    key_map = _get(ids, "keys")
    joins = _get(ids, "joins")
    new_observations = []
    for obs in _get(ledger, "observations"):
        cid = id_map[_get(obs, "observation_id")]
        d = dict(obs)
        d["claim_key"] = key_map[cid]
        d["claim_id"] = cid
        new_observations.append(d)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=new_observations,
                       events=_get(ledger, "events"))

    # Step 4
    kw = {"model": match_model, "cache_dir": cache_dir, "repo_root": repo_root}
    if call is not None:
        kw["call"] = call
    matched = cm.canonicalize(ledger, current, **kw)
    pairs = cm.find_contradictions(matched, current, **kw)
    judgments = cm.judge_values(matched, current, **kw)
    detection = dd.detect(matched, current, now=now, contradictions=pairs,
                          judgments=judgments, said=said, repo_root=repo_root)

    # Step 4a
    party = pr.resolve_parties(participants, entities, tables,
                               reserved=list(reserved) + list(lm.FIXED), **kw)
    run_by_id = {_get(r, "run_id"): r for r in _get(matched, "runs")}
    quotes = {}
    for obs in _get(matched, "observations"):
        run = run_by_id[_get(obs, "run_id")]
        if _get(run, "content_hash") != current.get(_get(run, "source_id")):
            continue
        key = _get(obs, "claim_key")
        if key not in quotes:
            quotes[key] = _get(_get(_get(obs, "fact"), "evidence"), "quote")
    findings = cc.find_cross_source(_get(detection, "claims"), tables, _get(party, "parties"),
                                    quotes=quotes, **kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs,
                              cross_source=findings, judgments=judgments, said=said,
                              repo_root=repo_root)

    # Step 5
    new_events = _get(detection, "new_events")
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=_get(matched, "runs"), observations=_get(matched, "observations"),
                      events=list(_get(matched, "events")) + list(new_events))

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=joins,
                                     repo_root=repo_root)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    by_kind = {}
    for disc in _get(detection, "discrepancies"):
        status = _get(disc, "status")
        counts[status] = counts.get(status, 0) + 1
        if status == "open":
            kind = _get(disc, "kind")
            by_kind[kind] = by_kind.get(kind, 0) + 1
    open_by_kind = {k: by_kind[k] for k in sorted(by_kind)}

    key_by_obs = {}
    for obs in _get(matched, "observations"):
        oid = _get(obs, "observation_id")
        if oid not in key_by_obs:
            key_by_obs[oid] = _get(obs, "claim_key")
    fact_claims = [[key_by_obs[oid] for oid in obs_ids] for obs_ids in extraction_obs_ids]

    current_state = {}
    events = final.events
    for claim in _get(detection, "claims"):
        if _get(claim, "kind") != "attribute" or _get(claim, "support") == 0:
            continue
        key = _get(claim, "claim_key")
        value = _get(claim, "current_value")
        did = dd.discrepancy_id("value_conflict", key)
        latest = None
        for ev in events:
            if _get(ev, "discrepancy_id") == did and _get(ev, "action") == "resolved":
                latest = ev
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
        open=counts["open"],
        accepted=counts["accepted"],
        resolved=counts["resolved"],
        open_by_kind=open_by_kind,
        parties=len(_get(party, "parties")),
        fact_claims=fact_claims,
        current=current_state,
    )
