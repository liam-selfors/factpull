"""Ledger pipeline: record extraction passes, detect discrepancies, model the ledger."""

import hashlib
import importlib.util
import json
import os
import sys
from collections import Counter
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

_MODELER_FIXED = LEDGER_TABLES[:9]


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


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen":
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent
    return os.path.dirname(p)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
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
                      repo_root="."):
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
    extraction_oids = []
    for extraction in extractions:
        source_id = extraction["source_id"]
        facts = extraction["facts"]
        digest = output_digest(facts)
        content_hash = current[source_id]
        rid = fl.run_id(source_id, content_hash, model_name, extraction["prompt_version"],
                        extraction["pass_no"], digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": model_name,
            "prompt_version": extraction["prompt_version"],
            "pass_no": extraction["pass_no"],
            "output_digest": digest,
            "started_at": now,
        })
        if rid not in seen_runs:
            runs_added += 1
            seen_runs.add(rid)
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
                observations_added += 1
                seen_obs.add(oid)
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
        cid = id_map[_get(o, "observation_id")]
        d = dict(o)
        d["claim_key"] = key_map[cid]
        d["claim_id"] = cid
        new_obs.append(d)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=new_obs, events=_get(ledger, "events"))

    # Step 4
    kw = {"model": match_model, "cache_dir": cache_dir, "repo_root": repo_root}
    if call is not None:
        kw["call"] = call
    matched = cm.canonicalize(ledger, current, **kw)
    pairs = cm.find_contradictions(matched, current, **kw)
    judgments = cm.judge_values(matched, current, **kw)
    party = pr.resolve_parties(participants, entities, tables,
                               reserved=list(reserved) + list(_MODELER_FIXED), **kw)
    party_list = _get(party, "parties")

    ref_to_party = {}
    names = {}
    for p in party_list:
        pid = _get(p, "party_id")
        names[pid] = _get(p, "name")
        for m in _get(p, "members"):
            if _get(m, "member_kind") == "participant":
                ref_to_party.setdefault(_get(m, "member_ref"), pid)

    said_by_party = {}
    for src, entries in (said or {}).items():
        out = {}
        for mid, entry in entries.items():
            e = list(entry)
            if len(e) > 2:
                e[2] = ref_to_party.get(e[2])
            out[mid] = e
        said_by_party[src] = out

    detection = dd.detect(matched, current, now=now, contradictions=pairs, judgments=judgments,
                          said=said_by_party, names=names, repo_root=repo_root)

    # Step 4a
    matched_runs = _get(matched, "runs")
    matched_obs = _get(matched, "observations")
    run_by_id = {_get(r, "run_id"): r for r in matched_runs}
    quotes = {}
    for o in matched_obs:
        run = run_by_id[_get(o, "run_id")]
        if current.get(_get(run, "source_id")) == _get(run, "content_hash"):
            evidence = _get(_get(o, "fact"), "evidence")
            quotes.setdefault(_get(o, "claim_key"), _get(evidence, "quote"))
    findings = cc.find_cross_source(_get(detection, "claims"), tables, party_list, quotes=quotes, **kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs, cross_source=findings,
                              judgments=judgments, said=said_by_party, names=names, repo_root=repo_root)

    # Step 5
    new_events = list(_get(detection, "new_events"))
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=matched_runs, observations=matched_obs,
                      events=list(_get(matched, "events")) + new_events)

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved, joins=joins, repo_root=repo_root)
    party_model = _get(party, "model")
    _set(model, "entity_types", list(_get(model, "entity_types")) + list(_get(party_model, "entity_types")))
    _set(model, "relationships",
         list(_get(model, "relationships")) + list(_get(party_model, "relationships")))
    batches = list(batches) + list(_get(party, "batches"))

    discrepancies = _get(detection, "discrepancies")
    status_counts = Counter(_get(d, "status") for d in discrepancies)
    kind_counts = Counter(_get(d, "kind") for d in discrepancies if _get(d, "status") == "open")
    open_by_kind = {k: kind_counts[k] for k in sorted(kind_counts)}

    key_by_oid = {_get(o, "observation_id"): _get(o, "claim_key") for o in matched_obs}
    fact_claims = [[key_by_oid[oid] for oid in oids] for oids in extraction_oids]

    value_kinds = _get(dd, "VALUE_KINDS") if isinstance(dd, dict) else dd.VALUE_KINDS
    events = _get(final, "events")
    state = {}
    for claim in _get(detection, "claims"):
        if _get(claim, "kind") != "attribute" or _get(claim, "support") == 0:
            continue
        ck = _get(claim, "claim_key")
        value = _get(claim, "current_value")
        dids = {dd.discrepancy_id(k, ck) for k in value_kinds}
        latest = None
        for e in events:
            if _get(e, "action") == "resolved" and _get(e, "discrepancy_id") in dids:
                latest = e
        resolution = None
        if latest is not None and _get(latest, "value") == value:
            resolution = {"actor": _get(latest, "actor"), "at": _get(latest, "at"), "note": _get(latest, "note")}
        state[ck] = [value, resolution]

    return LedgerBuild(
        model=model,
        batches=batches,
        runs_added=runs_added,
        observations_added=observations_added,
        open=status_counts["open"],
        accepted=status_counts["accepted"],
        resolved=status_counts["resolved"],
        open_by_kind=open_by_kind,
        parties=len(party_list),
        fact_claims=fact_claims,
        current=state,
    )
