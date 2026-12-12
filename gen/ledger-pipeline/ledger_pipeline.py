"""Ledger pipeline: record extraction passes, detect discrepancies, model the ledger."""

import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass

LEDGER_TABLES = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
                 "discrepancy_observation", "audit_event", "open_discrepancy")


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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = os.path.dirname(os.path.realpath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        here = os.path.dirname(here)


def _load(slug, repo_root):
    mod_name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(base, mod_name + ".py"))
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def output_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def record_and_detect(extractions, current, *, ledger_dir, model_name, now, reserved=(),
                      match_model=None, call=None, cache_dir=None, repo_root="."):
    fact_ledger = _load("fact-ledger", repo_root)
    claim_matcher = _load("claim-matcher", repo_root)
    discrepancy_detector = _load("discrepancy-detector", repo_root)
    ledger_modeler = _load("ledger-modeler", repo_root)

    before = fact_ledger.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_obs = {_get(o, "observation_id") for o in _get(before, "observations")}

    runs = []
    observations = []
    runs_added = 0
    observations_added = 0
    for extraction in extractions:
        source_id = extraction["source_id"]
        pass_no = extraction["pass_no"]
        prompt_version = extraction["prompt_version"]
        facts = extraction["facts"]
        content_hash = current[source_id]
        digest = output_digest(facts)
        rid = fact_ledger.run_id(source_id, content_hash, model_name, prompt_version, pass_no, digest)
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
            oid = fact_ledger.observation_id(rid, fact)
            observations.append({
                "observation_id": oid,
                "run_id": rid,
                "claim_key": fact_ledger.claim_key(fact),
                "fact": fact,
                "message_id": message_id,
            })
            if oid not in seen_obs:
                seen_obs.add(oid)
                observations_added += 1

    fact_ledger.append(ledger_dir, runs, observations, [])
    ledger = fact_ledger.read(ledger_dir)

    extra = {} if call is None else {"call": call}
    matched = claim_matcher.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir,
                                         repo_root=repo_root, **extra)
    pairs = claim_matcher.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                              repo_root=repo_root, **extra)
    detection = discrepancy_detector.detect(matched, current, now=now, contradictions=pairs,
                                            repo_root=repo_root)
    new_events = list(_get(detection, "new_events"))

    fact_ledger.append(ledger_dir, [], [], new_events)
    final_ledger = fact_ledger.Ledger(
        runs=list(_get(matched, "runs")),
        observations=list(_get(matched, "observations")),
        events=list(_get(matched, "events")) + new_events,
    )

    result = ledger_modeler.model_ledger(final_ledger, detection, reserved=reserved, repo_root=repo_root)
    model, batches = result[0], result[1]

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    by_kind = {}
    for d in _get(detection, "discrepancies"):
        status = _get(d, "status")
        if status in counts:
            counts[status] += 1
        if status == "open":
            kind = _get(d, "kind")
            by_kind[kind] = by_kind.get(kind, 0) + 1

    return LedgerBuild(
        model=model,
        batches=batches,
        runs_added=runs_added,
        observations_added=observations_added,
        open=counts["open"],
        accepted=counts["accepted"],
        resolved=counts["resolved"],
        open_by_kind={k: by_kind[k] for k in sorted(by_kind)},
    )
