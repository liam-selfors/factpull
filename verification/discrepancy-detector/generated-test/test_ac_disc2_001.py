# hotdocs-criterion: sha256:238d0df41f117c3e57c0be5389d1a75fd3d30595050b1dba4bc23f3ee6625b9a
import dataclasses
import hashlib
import importlib.util
import json
import re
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


def _find_fact_ledger_path():
    candidates = []
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p / "fact-ledger")
                break
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen" / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    path = _find_fact_ledger_path()
    if path is not None:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            except OSError:
                pass
        try:
            return load_module(path, "fact_ledger").Ledger
        except Exception:
            pass

    @dataclasses.dataclass(eq=True)
    class Ledger:
        runs: list
        observations: list
        events: list

    return Ledger


def normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"],
                 normalize(fact["target_name"])]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, attribute, value):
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
        "evidence": evidence(),
    }


def entity_fact(entity_type, name, confidence=0.9):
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
        "evidence": evidence(confidence),
    }


def rel_fact(name, relation, target_type, target_name):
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
        "evidence": evidence(),
    }


def make_run(content_hash, pass_no, started_at, digest):
    rid = run_id("s", content_hash, "m", "p", pass_no, digest)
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


def make_obs(run, fact):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_ac_disc2_001_active_claims_values_and_current_value(tmp_path):
    Ledger = _ledger_class()

    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")

    o0 = make_obs(r0, attr_fact("Case thickness", "value", "3 cm"))
    o1 = make_obs(r1, attr_fact("Case thickness", "value", "2.5 cm"))
    o2 = make_obs(r2, attr_fact("case thickness", "value", "2.5 cm"))
    o3 = make_obs(r1, entity_fact("action_item", "Write report"))
    o4 = make_obs(r1, attr_fact("Case thickness", "value", "2 cm"))
    o5 = make_obs(r1, rel_fact("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o6 = make_obs(r2, rel_fact("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o7 = make_obs(r1, entity_fact("risk", "Yellow", 0.6))
    o8 = make_obs(r2, entity_fact("risk", "Yellow", 0.6))

    ledger = Ledger(
        runs=[r0, r1, r2],
        observations=[o0, o1, o2, o3, o4, o5, o6, o7, o8],
        events=[],
    )

    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path)
    )

    claims = list(field(detection, "claims"))
    assert [field(c, "claim_key") for c in claims] == [
        o1["claim_key"],
        o3["claim_key"],
        o5["claim_key"],
        o7["claim_key"],
    ]

    thickness = claims[0]
    assert field(thickness, "entity_name") == "Case thickness"
    assert field(thickness, "subject") == "value"
    assert field(thickness, "support") == 2
    assert field(thickness, "runs") == 2
    assert field(thickness, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(thickness, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(thickness, "current_value") == "2 cm"

    thickness_values = [
        v for v in field(detection, "values") if field(v, "claim_key") == o1["claim_key"]
    ]
    assert [(field(v, "value"), field(v, "observations")) for v in thickness_values] == [
        ("3 cm", 1),
        ("2.5 cm", 2),
        ("2 cm", 1),
    ]

    report = claims[1]
    assert field(report, "claim_key") == o3["claim_key"]
    assert field(report, "support") == 1
    assert field(report, "runs") == 2