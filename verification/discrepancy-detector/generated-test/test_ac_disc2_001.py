# hotdocs-criterion: sha256:450d30b5390cf49b800a0419d7afdaa2c3637b24f3e3ee74aa7b17f7b52e408e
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


def _load_fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _evidence(confidence):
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


def test_ac_disc2_001_active_observations_claims_and_values(tmp_path):
    fl = _load_fact_ledger()

    def make_run(content_hash, pass_no, started_at):
        rid = fl.run_id("s", content_hash, "m", "p", pass_no, "digest-" + content_hash + "-" + str(pass_no))
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": "digest-" + content_hash + "-" + str(pass_no),
            "started_at": started_at,
        }

    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z")

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    o0 = make_obs(r0, _attr("Case thickness", "3 cm"))
    o1 = make_obs(r1, _attr("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, _attr("case thickness", "2.5 cm"))
    o3 = make_obs(r1, _entity("action_item", "Write report"))
    o4 = make_obs(r1, _attr("Case thickness", "2 cm"))
    o5 = make_obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = make_obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = make_obs(r1, _entity("risk", "Yellow", 0.6))
    o8 = make_obs(r2, _entity("risk", "Yellow", 0.6))

    ledger = fl.Ledger(
        runs=[r0, r1, r2],
        observations=[o0, o1, o2, o3, o4, o5, o6, o7, o8],
        events=[],
    )

    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path)
    )

    claims = list(field(detection, "claims"))
    keys = [field(c, "claim_key") for c in claims]
    assert keys == [o1["claim_key"], o3["claim_key"], o5["claim_key"], o7["claim_key"]]
    assert o1["claim_key"] == o2["claim_key"] == o4["claim_key"] == o0["claim_key"]

    case = claims[0]
    assert field(case, "entity_name") == "Case thickness"
    assert field(case, "subject") == "value"
    assert field(case, "support") == 2
    assert field(case, "runs") == 2
    assert field(case, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(case, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(case, "current_value") == "2.5 cm"

    case_values = [
        (field(v, "value"), field(v, "observations"))
        for v in field(detection, "values")
        if field(v, "claim_key") == o1["claim_key"]
    ]
    assert case_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    write = claims[1]
    assert field(write, "support") == 1
    assert field(write, "runs") == 2