"""Ledger pipeline: record extraction passes in the fact ledger, detect
discrepancies, write audit events and model the ledger tables."""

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
    path = os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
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
                      entities=(), tables=(), repo_root="."):
    fl = _load("fact-ledger", repo_root)
    cm = _load("claim-matcher", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    lm = _load("ledger-modeler", repo_root)
    pr = _load("party-resolver", repo_root)
    cc = _load("cross-checker", repo_root)

    extra = {} if call is None else {"call": call}

    # Step 1
    before = fl.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    # Step 2
    runs = []
    observations = []
    runs_added = 0
    observations_added = 0
    for ext in extractions:
        source_id = ext["source_id"]
        pass_no = ext["pass_no"]
        prompt_version = ext["prompt_version"]
        facts = ext["facts"]
        content_hash = current[source_id]
        digest = output_digest(facts)
        rid = fl.run_id(source_id, content_hash, model_name, prompt_version, pass_no, digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": model_name,
            "prompt_version": prompt_version,
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": now,
        })
        if rid not in seen_runs:
            seen_runs.add(rid)
            runs_added += 1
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

    # Step 3
    fl.append(ledger_dir, runs, observations, [])
    ledger = fl.read(ledger_dir)

    # Step 4
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir,
                              repo_root=repo_root, **extra)
    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **extra)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **extra)
    detection = dd.detect(matched, current, now=now, contradictions=pairs,
                          judgments=judgments, repo_root=repo_root)

    # Step 4a
    party = pr.resolve_parties(list(participants), list(entities), list(tables),
                               model=match_model, cache_dir=cache_dir,
                               reserved=list(reserved) + list(lm.FIXED),
                               repo_root=repo_root, **extra)
    party_list = _get(party, "parties")
    run_by_id = {}
    for r in _get(matched, "runs"):
        run_by_id[_get(r, "run_id")] = r
    quotes = {}
    for o in _get(matched, "observations"):
        run = run_by_id[_get(o, "run_id")]
        if _get(run, "content_hash") != current.get(_get(run, "source_id")):
            continue
        key = _get(o, "claim_key")
        if key not in quotes:
            quotes[key] = _get(_get(_get(o, "fact"), "evidence"), "quote")
    findings = cc.find_cross_source(_get(detection, "claims"), list(tables), party_list,
                                    model=match_model, cache_dir=cache_dir, quotes=quotes,
                                    repo_root=repo_root, **extra)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs,
                              cross_source=findings, judgments=judgments, repo_root=repo_root)

    # Step 5
    new_events = list(_get(detection, "new_events"))
    fl.append(ledger_dir, [], [], new_events)
    final_ledger = fl.Ledger(
        runs=list(_get(matched, "runs")),
        observations=list(_get(matched, "observations")),
        events=list(_get(matched, "events")) + new_events,
    )

    # Step 6
    result = lm.model_ledger(final_ledger, detection, reserved=reserved, repo_root=repo_root)
    model, batches = result
    batches = list(batches)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches.extend(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    open_by_kind = {}
    for d in _get(detection, "discrepancies"):
        status = _get(d, "status")
        counts[status] = counts.get(status, 0) + 1
        if status == "open":
            kind = _get(d, "kind")
            open_by_kind[kind] = open_by_kind.get(kind, 0) + 1

    return LedgerBuild(
        model=model,
        batches=batches,
        runs_added=runs_added,
        observations_added=observations_added,
        open=counts["open"],
        accepted=counts["accepted"],
        resolved=counts["resolved"],
        open_by_kind={k: open_by_kind[k] for k in sorted(open_by_kind)},
        parties=len(party_list),
    )
