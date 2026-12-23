"""Ledger pipeline: record extraction passes, detect discrepancies, model the ledger."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
from collections import Counter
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
    "party",
    "party_member",
)

_MODELER_FIXED = LEDGER_TABLES[:9]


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
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        directory = Path(_tool_root()) / "gen" / slug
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
                      entities=(), tables=(), repo_root=os.getcwd()):
    fl = _load("fact-ledger", repo_root)
    ci = _load("claim-identity", repo_root)
    cm = _load("claim-matcher", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    lm = _load("ledger-modeler", repo_root)
    pr = _load("party-resolver", repo_root)
    cc = _load("cross-checker", repo_root)
    kw = {} if call is None else {"call": call}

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
        content_hash = current[source_id]
        facts = ext["facts"]
        digest = output_digest(facts)
        rid = fl.run_id(source_id, content_hash, model_name, ext["prompt_version"],
                        ext["pass_no"], digest)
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

    # Step 3a
    ids = ci.assign(ledger, ledger_dir, repo_root=repo_root)
    id_map = _get(ids, "ids")
    key_map = _get(ids, "keys")
    renamed = []
    for obs in _get(ledger, "observations"):
        cid = id_map[_get(obs, "observation_id")]
        new = dict(obs)
        new["claim_key"] = key_map[cid]
        new["claim_id"] = cid
        renamed.append(new)
    ledger = fl.Ledger(runs=_get(ledger, "runs"), observations=renamed,
                       events=_get(ledger, "events"))

    # Step 4
    matched = cm.canonicalize(ledger, current, model=match_model, cache_dir=cache_dir,
                              repo_root=repo_root, **kw)
    pairs = cm.find_contradictions(matched, current, model=match_model, cache_dir=cache_dir,
                                   repo_root=repo_root, **kw)
    judgments = cm.judge_values(matched, current, model=match_model, cache_dir=cache_dir,
                                repo_root=repo_root, **kw)
    detection = dd.detect(matched, current, now=now, contradictions=pairs,
                          judgments=judgments, repo_root=repo_root)

    # Step 4a
    party = pr.resolve_parties(participants, entities, tables, model=match_model,
                               cache_dir=cache_dir,
                               reserved=list(reserved) + list(_MODELER_FIXED),
                               repo_root=repo_root, **kw)
    matched_runs = _get(matched, "runs")
    matched_obs = _get(matched, "observations")
    run_by_id = {_get(r, "run_id"): r for r in matched_runs}
    quotes = {}
    for obs in matched_obs:
        run = run_by_id[_get(obs, "run_id")]
        key = _get(obs, "claim_key")
        if current.get(_get(run, "source_id")) == _get(run, "content_hash") and key not in quotes:
            quotes[key] = _get(_get(_get(obs, "fact"), "evidence"), "quote")
    findings = cc.find_cross_source(_get(detection, "claims"), tables, _get(party, "parties"),
                                    model=match_model, cache_dir=cache_dir, quotes=quotes,
                                    repo_root=repo_root, **kw)
    if findings:
        detection = dd.detect(matched, current, now=now, contradictions=pairs,
                              cross_source=findings, judgments=judgments,
                              repo_root=repo_root)

    # Step 5
    new_events = _get(detection, "new_events")
    fl.append(ledger_dir, [], [], new_events)
    final = fl.Ledger(runs=matched_runs, observations=matched_obs,
                      events=list(_get(matched, "events")) + list(new_events))

    # Step 6
    model, batches = lm.model_ledger(final, detection, reserved=reserved,
                                     joins=_get(ids, "joins"), repo_root=repo_root)
    party_model = _get(party, "model")
    _get(model, "entity_types").extend(_get(party_model, "entity_types"))
    _get(model, "relationships").extend(_get(party_model, "relationships"))
    batches = list(batches) + list(_get(party, "batches"))

    discrepancies = _get(detection, "discrepancies")
    statuses = Counter(_get(d, "status") for d in discrepancies)
    open_kinds = Counter(_get(d, "kind") for d in discrepancies if _get(d, "status") == "open")

    return LedgerBuild(
        model=model,
        batches=batches,
        runs_added=runs_added,
        observations_added=observations_added,
        open=statuses["open"],
        accepted=statuses["accepted"],
        resolved=statuses["resolved"],
        open_by_kind={k: open_kinds[k] for k in sorted(open_kinds)},
        parties=len(_get(party, "parties")),
    )
