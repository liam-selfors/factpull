# hotdocs-criterion: sha256:a74b53f0982f3a82661b2cca3a959f7107bbf506dc8f74e20fb89319ac0cd33e
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )


def _load_fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(confidence):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, attribute, value, confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": attribute,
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


def _run(fl, content_hash, model, prompt_version, pass_no, digest, started_at):
    rid = fl.run_id("s", content_hash, model, prompt_version, pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": model,
        "prompt_version": prompt_version,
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


def test_active_claims_and_values():
    fl = _load_fact_ledger()

    r0 = _run(fl, "h0", "m", "p", 1, "d0", "2026-12-01T10:00:00Z")
    r1 = _run(fl, "h1", "m", "p", 1, "d1", "2026-12-09T10:00:00Z")
    r2 = _run(fl, "h1", "m", "p", 2, "d2", "2026-12-09T10:00:01Z")

    f0 = _attr("Case thickness", "value", "3 cm")
    f1 = _attr("Case thickness", "value", "2.5 cm")
    f2 = _attr("case thickness", "value", "2.5 cm")
    f3 = _entity("action_item", "Write report")
    f4 = _attr("Case thickness", "value", "2 cm")
    f5 = _rel("Remove LCD", "supersedes", "decision", "Basic LCD")
    f6 = _rel("Remove LCD", "supersedes", "decision", "Basic LCD")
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
    ledger = fl.Ledger(runs=[r0, r1, r2], observations=observations, events=[])

    repo_root = str(_gen_dir().parent)
    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=repo_root
    )

    claims = list(field(detection, "claims"))
    expected_keys = [fl.claim_key(f1), fl.claim_key(f3), fl.claim_key(f5), fl.claim_key(f7)]
    assert [field(c, "claim_key") for c in claims] == expected_keys

    case = claims[0]
    assert field(case, "entity_name") == "Case thickness"
    assert field(case, "subject") == "value"
    assert field(case, "support") == 2
    assert field(case, "runs") == 2
    assert field(case, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(case, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(case, "current_value") == "2.5 cm"

    case_key = fl.claim_key(f1)
    case_values = [
        (field(v, "value"), field(v, "observations"))
        for v in field(detection, "values")
        if field(v, "claim_key") == case_key
    ]
    assert case_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    report = claims[1]
    assert field(report, "support") == 1
    assert field(report, "runs") == 2