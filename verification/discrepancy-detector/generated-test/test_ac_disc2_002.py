# hotdocs-criterion: sha256:29d765f4ce5eff66e5626f9af42dc5165b257662569cd0da17572704ff125ce3
import dataclasses
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and hasattr(existing, "Ledger"):
            return existing.Ledger
        here = Path(discrepancy_detector.__file__).resolve()
        gen = None
        for p in here.parents:
            if p.name == "gen":
                gen = p
                break
        if gen is None:
            return _FallbackLedger
        base = gen / "fact-ledger"
        flat = base / "fact_ledger.py"
        path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _FallbackLedger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _FallbackLedger


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def _claim_key(fact):
    k = fact["kind"]
    if k == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif k == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value, confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(confidence),
    }


def _entity(entity_type, name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(confidence),
    }


def _rel(name, relation, target_type, target_name, confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(confidence),
    }


def _run(content_hash, pass_no, started_at):
    digest = "digest-" + content_hash + "-" + str(pass_no)
    rid = _run_id("s", content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _obs(run, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build(include_o8=True):
    r1 = _run("h1", 1, "2026-12-09T10:00:00Z")
    r2 = _run("h1", 2, "2026-12-09T10:00:01Z")
    r0 = _run("h0", 1, "2026-12-01T10:00:00Z")
    obs = {
        "o0": _obs(r0, _attr("Case thickness", "3 cm")),
        "o1": _obs(r1, _attr("Case thickness", "2.5 cm")),
        "o2": _obs(r2, _attr("case thickness", "2.5 cm")),
        "o3": _obs(r1, _entity("action_item", "Write report")),
        "o4": _obs(r1, _attr("Case thickness", "2 cm")),
        "o5": _obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD")),
        "o6": _obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD")),
        "o7": _obs(r1, _entity("risk", "Yellow", 0.6)),
        "o8": _obs(r2, _entity("risk", "Yellow", 0.6)),
    }
    order = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"]
    if include_o8:
        order.append("o8")
    Ledger = _ledger_class()
    ledger = Ledger(runs=[r1, r2, r0], observations=[obs[k] for k in order], events=[])
    return ledger, obs


def _detect(ledger):
    return discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")


def test_ac_disc2_002_four_kinds():
    ledger, obs = _build()
    det = _detect(ledger)
    discs = list(field(det, "discrepancies"))

    ct_key = obs["o1"]["claim_key"]
    wr_key = obs["o3"]["claim_key"]
    rl_key = obs["o5"]["claim_key"]
    y_key = obs["o7"]["claim_key"]

    got = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert got == [
        ("value_conflict", "open", ct_key),
        ("unstable", "open", wr_key),
        ("superseded", "accepted", rl_key),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        obs["o1"]["observation_id"],
        obs["o2"]["observation_id"],
        obs["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", ct_key)
    assert field(vc, "discrepancy_id") == _sha16("value_conflict|" + ct_key)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != y_key for d in discs)


def test_ac_disc2_002_unstable_not_low_support():
    ledger, obs = _build(include_o8=False)
    det = _detect(ledger)
    discs = list(field(det, "discrepancies"))
    y_key = obs["o7"]["claim_key"]
    yellow = [d for d in discs if field(d, "claim_key") == y_key]
    assert not any(field(d, "kind") == "low_support" for d in yellow)
    assert any(field(d, "kind") == "unstable" for d in yellow)