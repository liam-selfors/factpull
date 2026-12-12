# hotdocs-criterion: sha256:ce50852b7e28f138e3039c9b8c9fce094534de9d22ef194c3364b609f986556d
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


def _fact_ledger():
    gen = next(
        p
        for p in Path(discrepancy_detector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "fact-ledger"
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


def _attribute(entity_name, value):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": entity_name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


def _entity(entity_type, entity_name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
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


def test_ac_disc2_001_active_observations_claims_and_values(tmp_path):
    fl = _fact_ledger()

    def make_run(content_hash, pass_no, started_at, digest):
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

    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    o0 = make_obs(r0, _attribute("Case thickness", "3 cm"))
    o1 = make_obs(r1, _attribute("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, _attribute("case thickness", "2.5 cm"))
    o3 = make_obs(r1, _entity("action_item", "Write report"))
    o4 = make_obs(r1, _attribute("Case thickness", "2 cm"))
    o5 = make_obs(r1, _relationship())
    o6 = make_obs(r2, _relationship())
    o7 = make_obs(r1, _entity("risk", "Yellow", 0.6))
    o8 = make_obs(r2, _entity("risk", "Yellow", 0.6))

    ledger = fl.Ledger(
        runs=[r1, r2, r0],
        observations=[o0, o1, o2, o3, o4, o5, o6, o7, o8],
        events=[],
    )

    detection = discrepancy_detector.detect(
        ledger,
        {"s": "h1"},
        now="2026-12-09T11:00:00Z",
        repo_root=str(tmp_path),
    )

    claims = list(field(detection, "claims"))
    keys = [field(c, "claim_key") for c in claims]
    assert keys == [
        o1["claim_key"],
        o3["claim_key"],
        o5["claim_key"],
        o7["claim_key"],
    ]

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
        for v in field(detection, "values")
        if field(v, "claim_key") == o1["claim_key"]
    ]
    assert ct_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    wr = claims[1]
    assert field(wr, "support") == 1
    assert field(wr, "runs") == 2