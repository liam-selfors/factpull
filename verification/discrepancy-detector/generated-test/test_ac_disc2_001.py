# hotdocs-criterion: sha256:b522761c40e8c088593952512d252aab46695ac4f4c7de7663febfe40251af30
import importlib.util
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
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attribute(name, value):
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


def _relationship():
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


def _run(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def test_ac_disc2_001_active_observations_claims_values_and_current_value():
    fl = _fact_ledger()

    runs = [
        _run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
        _run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
        _run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
    ]
    specs = [
        ("o0", "r0", _attribute("Case thickness", "3 cm")),
        ("o1", "r1", _attribute("Case thickness", "2.5 cm")),
        ("o2", "r2", _attribute("case thickness", "2.5 cm")),
        ("o3", "r1", _entity("action_item", "Write report")),
        ("o4", "r1", _attribute("Case thickness", "2 cm")),
        ("o5", "r1", _relationship()),
        ("o6", "r2", _relationship()),
        ("o7", "r1", _entity("risk", "Yellow", 0.6)),
        ("o8", "r2", _entity("risk", "Yellow", 0.6)),
    ]
    observations = []
    keys = {}
    for oid, rid, fact in specs:
        key = fl.claim_key(fact)
        keys[oid] = key
        observations.append(
            {"observation_id": oid, "run_id": rid, "claim_key": key, "fact": fact, "message_id": None}
        )

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])

    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root())
    )

    claims = list(field(detection, "claims"))
    claim_keys = [field(c, "claim_key") for c in claims]
    assert claim_keys == [keys["o1"], keys["o3"], keys["o5"], keys["o7"]]

    case = claims[0]
    assert field(case, "entity_name") == "Case thickness"
    assert field(case, "subject") == "value"
    assert field(case, "support") == 2
    assert field(case, "runs") == 2
    assert field(case, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(case, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(case, "current_value") == "2 cm"

    case_values = [
        (field(v, "value"), field(v, "observations"))
        for v in field(detection, "values")
        if field(v, "claim_key") == keys["o1"]
    ]
    assert case_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    report = claims[1]
    assert field(report, "claim_key") == keys["o3"]
    assert field(report, "support") == 1
    assert field(report, "runs") == 2