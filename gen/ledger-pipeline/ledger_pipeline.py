"""Ledger pipeline: record extraction passes, detect discrepancies, model the ledger."""

import hashlib
import importlib.util
import json
import os
import sys
from dataclasses import dataclass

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

_MODELER_TABLES = LEDGER_TABLES[:8]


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


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return os.path.dirname(path)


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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def output_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def record_and_detect(extractions, current, *, ledger_dir, model_name, now, reserved=(),
                      match_model=None, call=None, cache_dir=None, participants=(),
                      entities=(), tables=(), repo_root="."):
    fact_ledger = _load("fact-ledger", repo_root)
    claim_matcher = _load("claim-matcher", repo_root)
    detector = _load("discrepancy-detector", repo_root)
    modeler = _load("ledger-modeler", repo_root)
    party_resolver = _load("party-resolver", repo_root)
    cross_checker = _load("cross-checker", repo_root)

    # Step 1
    before = fact_ledger.read(ledger_dir)
    seen_runs = {_get(r, "run_id") for r in _get(before, "runs")}
    seen_observations = {_get(o, "observation_id") for o in _get(before, "observations")}

    # Step 2
    runs = []
    observations = []
    runs_added = 0
    observations_added = 0
    for extraction in extractions:
        source_id = extraction["source_id"]
        facts = extraction["facts"]
        digest = output_digest(facts)
        content_hash = current[source_id]
        rid = fact_ledger.run_id(source_id, content_hash, model_name,
                                 extraction["prompt_version"], extraction["pass_no"], digest)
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
            oid = fact_ledger.observation_id(rid, fact)
            observations.append({
                "observation_id": oid,
                "run_id": rid,
                "claim_key": fact_ledger.claim_key(fact),
                "fact": fact,
                "message_id": message_id,
            })
            if oid not in seen_observations:
                seen_observations.add(oid)
                observations_added += 1

    # Step 3
    fact_ledger.append(ledger_dir, runs, observations, [])
    ledger = fact_ledger.read(ledger_dir)

    # Step 4
    extra = {} if call is None else {"call": call}
    matched = claim_matcher.canonicalize(ledger, current, model=match_model,
                                         cache_dir=cache_dir, **extra)
    pairs = claim_matcher.find_contradictions(matched, current, model=match_model,
                                              cache_dir=cache_dir, **extra)
    detection = detector.detect(matched, current, now=now, contradictions=pairs)

    # Step 4a
    party = party_resolver.resolve_parties(
        participants, entities, tables, model=match_model, cache_dir=cache_dir,
        reserved=[*reserved, *_MODELER_TABLES], **extra)
    parties = _get(party, "parties")

    runs_by_id = {_get(r, "run_id"): r for r in _get(matched, "runs")}
    quotes = {}
    for observation in _get(matched, "observations"):
        run = runs_by_id[_get(observation, "run_id")]
        if current.get(_get(run, "source_id")) == _get(run, "content_hash"):
            key = _get(observation, "claim_key")
            if key not in quotes:
                quotes[key] = _get(_get(_get(observation, "fact"), "evidence"), "quote")

    findings = cross_checker.find_cross_source(
        _get(detection, "claims"), tables, parties, model=match_model,
        cache_dir=cache_dir, quotes=quotes, **extra)
    if findings:
        detection = detector.detect(matched, current, now=now, contradictions=pairs,
                                    cross_source=findings)

    # Step 5
    new_events = _get(detection, "new_events")
    fact_ledger.append(ledger_dir, [], [], new_events)
    final = fact_ledger.Ledger(
        runs=_get(matched, "runs"),
        observations=_get(matched, "observations"),
        events=list(_get(matched, "events")) + list(new_events),
    )

    # Step 6
    model, batches = modeler.model_ledger(final, detection, reserved=reserved)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    kinds = {}
    for discrepancy in _get(detection, "discrepancies"):
        status = _get(discrepancy, "status")
        counts[status] += 1
        if status == "open":
            kind = _get(discrepancy, "kind")
            kinds[kind] = kinds.get(kind, 0) + 1
    open_by_kind = {kind: kinds[kind] for kind in sorted(kinds)}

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
    )
