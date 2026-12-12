# hotdocs-criterion: sha256:65264f2841b3b91c4571368ea9982d3d837d2c76400c0479adf5c5087b11b317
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


def _gen_dir():
    return next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )


def _fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(confidence):
    return {
        "source_id": "s",
        "location": {"start": 0, "end": 1},
        "quote": "q",
        "confidence": confidence,
    }


def _attribute(name, value, confidence=0.9):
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


def _relationship(name, relation, target_type, target_name, confidence=0.9):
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


def test_active_observations_claims_and_values():
    fl = _fact_ledger()

    r0 = _run(fl, "h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = _run(fl, "h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run(fl, "h1", 2, "2026-12-09T10:00:01Z", "d2")

    o0 = _obs(fl, r0, _attribute("Case thickness", "3 cm"))
    o1 = _obs(fl, r1, _attribute("Case thickness", "2.5 cm"))
    o2 = _obs(fl, r2, _attribute("case thickness", "2.5 cm"))
    o3 = _obs(fl, r1, _entity("action_item", "Write report"))
    o4 = _obs(fl, r1, _attribute("Case thickness", "2 cm"))
    o5 = _obs(fl, r1, _relationship("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = _obs(fl, r2, _relationship("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = _obs(fl, r1, _entity("risk", "Yellow", 0.6))
    o8 = _obs(fl, r2, _entity("risk", "Yellow", 0.6))

    ledger = fl.Ledger(
        runs=[r1, r2, r0],
        observations=[o0, o1, o2, o3, o4, o5, o6, o7, o8],
        events=[],
    )

    detection = discrepancy_detector.detect(
        ledger,
        {"s": "h1"},
        now="2026-12-09T11:00:00Z",
        repo_root=str(_gen_dir().parent),
    )

    claims = list(field(detection, "claims"))
    keys = [field(c, "claim_key") for c in claims]
    assert keys == [o1["claim_key"], o3["claim_key"], o5["claim_key"], o7["claim_key"]]

    thickness = claims[0]
    assert field(thickness, "entity_name") == "Case thickness"
    assert field(thickness, "subject") == "value"
    assert field(thickness, "support") == 2
    assert field(thickness, "runs") == 2
    assert field(thickness, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(thickness, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(thickness, "current_value") == "2.5 cm"

    thickness_values = [
        (field(v, "value"), field(v, "observations"))
        for v in field(detection, "values")
        if field(v, "claim_key") == o1["claim_key"]
    ]
    assert thickness_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    report = claims[1]
    assert field(report, "support") == 1
    assert field(report, "runs") == 2