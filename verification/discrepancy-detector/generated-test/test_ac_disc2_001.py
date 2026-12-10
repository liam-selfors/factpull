# hotdocs-criterion: sha256:5e819c953588fa1addf2604092a5358722f1ddafbe4de35df0eb104e75baed5d
import importlib.util
import os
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


def _tool_root():
    return next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    ).parent


def _fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value):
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
        "evidence": _evidence(),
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


def _rel():
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": "Remove LCD",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": "Basic LCD",
        "relation": "supersedes",
        "evidence": _evidence(),
    }


def _run(fl, content_hash, pass_no, started_at, digest):
    rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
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


def _obs(fl, run, fact):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_ac_disc2_001_active_observations_claims_and_values():
    fl = _fact_ledger()
    r1 = _run(fl, "h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run(fl, "h1", 2, "2026-12-09T10:00:01Z", "d2")
    r0 = _run(fl, "h0", 1, "2026-12-01T10:00:00Z", "d0")

    f0 = _attr("Case thickness", "3 cm")
    f1 = _attr("Case thickness", "2.5 cm")
    f2 = _attr("case thickness", "2.5 cm")
    f3 = _entity("action_item", "Write report")
    f4 = _attr("Case thickness", "2 cm")
    f5 = _rel()
    f6 = _rel()
    f7 = _entity("risk", "Yellow", 0.6)
    f8 = _entity("risk", "Yellow", 0.6)

    observations = [
        _obs(fl, r0, f0),
        _obs(fl, r1, f1),
        _obs(fl, r2, f2),
        _obs(fl, r1, f3),
        _obs(fl, r1, f4),
        _obs(fl, r1, f5),
        _obs(fl, r2, f6),
        _obs(fl, r1, f7),
        _obs(fl, r2, f8),
    ]
    ledger = fl.Ledger(runs=[r1, r2, r0], observations=observations, events=[])

    det = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root())
    )

    claims = list(field(det, "claims"))
    expected_keys = [fl.claim_key(f1), fl.claim_key(f3), fl.claim_key(f5), fl.claim_key(f7)]
    assert [field(c, "claim_key") for c in claims] == expected_keys

    ct = claims[0]
    assert field(ct, "entity_name") == "Case thickness"
    assert field(ct, "subject") == "value"
    assert field(ct, "support") == 2
    assert field(ct, "runs") == 2
    assert field(ct, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(ct, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(ct, "current_value") == "2.5 cm"

    ct_values = [
        (field(v, "value"), field(v, "observations"))
        for v in field(det, "values")
        if field(v, "claim_key") == expected_keys[0]
    ]
    assert ct_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    wr = claims[1]
    assert field(wr, "entity_name") == "Write report"
    assert field(wr, "support") == 1
    assert field(wr, "runs") == 2