# hotdocs-criterion: sha256:627212d0985896c02fb77bc328c6a9137c70a6e6767b282f520f2d65352108cc
import importlib.util
import os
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(source_id, quote, confidence):
    return {"source_id": source_id, "location": None, "quote": quote, "confidence": confidence}


def _entity(entity_type, entity_name, source_id, quote="q", confidence=0.9):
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
        "evidence": _evidence(source_id, quote, confidence),
    }


def _attribute(entity_type, entity_name, attribute, value, source_id, quote="q", confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, quote, confidence),
    }


def _relationship(entity_type, entity_name, relation, target_type, target_name, source_id, quote="q", confidence=0.9):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(source_id, quote, confidence),
    }


def test_ac_disc2_006_low_support_only(tmp_path):
    fl = _fact_ledger()

    def make_run(source_id, content_hash, pass_no, started_at):
        digest = "d" + str(pass_no) + source_id
        rid = fl.run_id(source_id, content_hash, "m", "p", pass_no, digest)
        return {
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": started_at,
        }

    r1 = make_run("s", "h", 1, "2026-12-09T10:00:00Z")
    r2 = make_run("s", "h", 2, "2026-12-09T10:00:01Z")
    ru = make_run("u", "hu", 1, "2026-12-09T10:00:00Z")

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    p1 = make_obs(r1, _relationship("action_item", "Report", "owned_by", "person", "Ada", "s"))
    p2 = make_obs(r2, _relationship("action_item", "Report", "owned_by", "person", "Ada", "s"))
    p3 = make_obs(r1, _entity("decision", "Ship", "s", quote="Ada said ship"))
    p4 = make_obs(r2, _entity("decision", "Ship", "s", quote="ship it"))
    p5 = make_obs(r1, _attribute("decision", "Case", "thickness", "3 cm", "s"))
    p6 = make_obs(r2, _attribute("decision", "Case", "thickness", "3 cm", "s"))
    q1 = make_obs(ru, _entity("risk", "Weak", "u", quote="w", confidence=0.6))
    q2 = make_obs(ru, _entity("risk", "Strong", "u", quote="q", confidence=0.9))

    ledger = fl.Ledger(runs=[r1, r2, ru], observations=[p1, p2, p3, p4, p5, p6, q1, q2], events=[])
    current = {"s": "h", "u": "hu"}

    result = discrepancy_detector.detect(ledger, current, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path))

    expected_id = discrepancy_detector.discrepancy_id("low_support", "entity|risk|weak")
    discrepancies = list(field(result, "discrepancies"))
    assert len(discrepancies) == 1
    d = discrepancies[0]
    assert field(d, "discrepancy_id") == expected_id
    assert field(d, "kind") == "low_support"
    assert field(d, "claim_key") == "entity|risk|weak"
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["true"]
    assert list(field(d, "observation_ids")) == [q1["observation_id"]]
    assert list(field(d, "source_ids")) == ["u"]
    assert field(d, "suggested_check") == "One weak sighting (confidence 0.6). Confirm \"w\" in u."
    assert field(d, "opened_at") == "2026-12-09T11:00:00Z"

    key = "attribute|decision|case|thickness"
    matching = [v for v in field(result, "values") if field(v, "claim_key") == key]
    assert len(matching) == 1
    cv = matching[0]
    assert field(cv, "claim_key") == key
    assert field(cv, "value") == "3 cm"
    assert field(cv, "observations") == 2
    assert field(cv, "first_seen") == "2026-12-09T10:00:00Z"
    assert field(cv, "last_seen") == "2026-12-09T10:00:01Z"

    new_events = list(field(result, "new_events"))
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "action") == "opened"
    assert field(ev, "discrepancy_id") == expected_id