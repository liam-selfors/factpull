"""Ledger pipeline: record extraction passes into the fact ledger, detect
discrepancies, write audit events and model the ledger tables."""

import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path

LEDGER_TABLES = ("extraction_run", "observation", "claim", "claim_value", "discrepancy",
                 "discrepancy_observation", "audit_event", "open_discrepancy",
                 "party", "party_member")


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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = Path(__file__).resolve()
    return next(p for p in here.parents if p.name == "gen").parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        directory = _tool_root() / "gen" / slug
    path = (directory / (name + ".py")).resolve()
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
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


def record_and_detect(extractions, current, *, ledger_dir, model_name, now, reserved=(),
                      match_model=None, call=None, cache_dir=None, participants=(),
                      entities=(), tables=(), repo_root="."):
    fl = _load("fact-ledger", repo_root)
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
    for extraction in extractions:
        source_id = extraction["source_id"]
        content_hash = current[source_id]
        digest = output_digest(extraction["facts"])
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
        for fact, message_id in extraction["facts"]:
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
    call_kw = {} if call is None else {"call": call}
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir,
                              repo_root=repo_root, **call_kw)
    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **call_kw)
    detection = dd.detect(matched, current, now=now, contradictions=pairs, repo_root=repo_root)

    # Step 4a
    party = pr.resolve_parties(participants, entities, tables, model=match_model,
                               cache_dir=cache_dir,
                               reserved=list(reserved) + list(getattr(lm, "FIXED")),
                               repo_root=repo_root, **call_kw)
    run_hash = {_get(r, "run_id"): (_get(r, "source_id"), _get(r, "content_hash"))
                for r in _get(matched, "runs")}
    quotes = {}
    for obs in _get(matched, "observations"):
        source_id, content_hash = run_hash[_get(obs, "run_id")]
        key = _get(obs, "claim_key")
        if content_hash == current.get(source_id) and key not in quotes:
            quotes[key] = _get(_get(_get(obs, "fact"), "evidence"), "quote")
    findings = cc.find_cross_source(_get(detection, "claims"), tables, _get(party, "parties"),
                                    model=match_model, cache_dir=cache_dir, quotes=quotes,
                                    repo_root=repo_root, **call_kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs,
                              cross_source=findings, repo_root=repo_root)

    # Step 5
    new_events = list(_get(detection, "new_events"))
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=list(_get(matched, "runs")),
                      observations=list(_get(matched, "observations")),
                      events=list(_get(matched, "events")) + new_events)

    # Step 6
    result = lm.model_ledger(final, detection, reserved=reserved, repo_root=repo_root)
    model, batches = result[0], result[1]
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    counts = {"open": 0, "accepted": 0, "resolved": 0}
    open_by_kind = {}
    for disc in _get(detection, "discrepancies"):
        status = _get(disc, "status")
        counts[status] = counts.get(status, 0) + 1
        if status == "open":
            kind = _get(disc, "kind")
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
        parties=len(_get(party, "parties")),
    )
