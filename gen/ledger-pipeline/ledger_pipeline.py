"""Ledger pipeline: record extraction runs, detect discrepancies, model the ledger."""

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
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load(slug, repo_root):
    module_name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, module_name + ".py"))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def output_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def record_and_detect(extractions, current, *, ledger_dir, model_name, now, reserved=(), match_model=None,
                      call=None, cache_dir=None, participants=(), entities=(), tables=(), repo_root="."):
    fl = _load("fact-ledger", repo_root)
    cm = _load("claim-matcher", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    lm = _load("ledger-modeler", repo_root)
    pr = _load("party-resolver", repo_root)
    cc = _load("cross-checker", repo_root)

    llm = {} if call is None else {"call": call}

    # Step 1
    before = fl.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    # Step 2
    runs = []
    observations = []
    runs_added = 0
    observations_added = 0
    for extraction in extractions:
        source_id = extraction["source_id"]
        content_hash = current[source_id]
        facts = extraction["facts"]
        digest = output_digest(facts)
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
                              repo_root=repo_root, **llm)
    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **llm)
    detection = dd.detect(matched, current, now=now, contradictions=pairs, repo_root=repo_root)

    # Step 4a
    party = pr.resolve_parties(participants, entities, tables, model=match_model, cache_dir=cache_dir,
                               reserved=list(reserved) + list(lm.FIXED), repo_root=repo_root, **llm)
    matched_runs = _get(matched, "runs")
    matched_obs = _get(matched, "observations")
    matched_events = _get(matched, "events")
    run_by_id = {_get(r, "run_id"): r for r in matched_runs}
    quotes = {}
    for obs in matched_obs:
        run = run_by_id[_get(obs, "run_id")]
        if _get(run, "content_hash") != current.get(_get(run, "source_id")):
            continue
        key = _get(obs, "claim_key")
        if key not in quotes:
            quotes[key] = _get(_get(obs, "fact"), "evidence")["quote"]
    findings = cc.find_cross_source(_get(detection, "claims"), tables, _get(party, "parties"),
                                    model=match_model, cache_dir=cache_dir, quotes=quotes,
                                    repo_root=repo_root, **llm)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs, cross_source=findings,
                              repo_root=repo_root)

    # Step 5
    new_events = _get(detection, "new_events")
    fl.append(ledger_dir, [], [], new_events)
    final_ledger = fl.Ledger(runs=list(matched_runs), observations=list(matched_obs),
                             events=list(matched_events) + list(new_events))

    # Step 6
    model, batches = lm.model_ledger(final_ledger, detection, reserved=reserved, repo_root=repo_root)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    by_kind = {}
    for disc in _get(detection, "discrepancies"):
        status = _get(disc, "status")
        counts[status] += 1
        if status == "open":
            kind = _get(disc, "kind")
            by_kind[kind] = by_kind.get(kind, 0) + 1
    open_by_kind = {k: by_kind[k] for k in sorted(by_kind)}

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
    )
