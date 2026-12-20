# hotdocs-criterion: sha256:1d1af88873eeccc2fbbdc1b880aab99f9b0307c1fef6a66b3d7d545b8bd38d92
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
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


EVIDENCE = {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def entity(entity_type, name):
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
        "evidence": dict(EVIDENCE),
    }


def attribute(entity_type, name, attr, value):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attr,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": dict(EVIDENCE),
    }


def relationship(entity_type, name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": dict(EVIDENCE),
    }


def run(run_id, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d" + str(pass_no),
        "started_at": started_at,
    }


def build_ledger(with_reopened):
    fl = _fact_ledger()

    def obs(oid, run_id, fact, extra=None):
        o = {
            "observation_id": oid,
            "run_id": run_id,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        if extra:
            o.update(extra)
        return o

    a7_fact = entity("person", "Cy")
    a7_fact["entity_key"] = "entity|person|cyrus"
    a10_fact = relationship("action_item", "Plan", "informs", "person", "Cyrus")
    a10_fact["target_key"] = "entity|person|cy"

    observations = [
        obs("a1", "r1", entity("risk", "Delay")),
        obs("a2", "r1", attribute("risk", "Delay", "cost", "5k")),
        obs("a3", "r1", relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        obs("a4", "r2", relationship("action_item", "Plan", "owned_by", "person", "Ada")),
        obs("a5", "r1", relationship("action_item", "Plan", "raised_by", "person", "Bo")),
        obs("a6", "r1", entity("person", "Bo")),
        obs("a7", "r1", a7_fact, {"entity_key": "entity|person|cyrus"}),
        obs("a8", "r1", entity("person", "Cyrus")),
        obs("a9", "r2", entity("person", "Cyrus")),
        obs("a10", "r1", a10_fact, {"target_key": "entity|person|cy"}),
        obs("b1", "r1", attribute("decision", "Case", "material", "plastic")),
        obs("b2", "r2", attribute("decision", "Case", "material", "rubber")),
    ]
    runs = [
        run("r1", 1, "2026-12-09T10:00:00Z"),
        run("r2", 2, "2026-12-09T10:00:01Z"),
    ]
    did = discrepancy_detector.discrepancy_id(
        "value_conflict", "attribute|decision|case|material"
    )
    events = [
        {
            "event_id": "e1",
            "at": "2026-12-09T09:00:00Z",
            "discrepancy_id": did,
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": "plastic|rubber",
        },
        {
            "event_id": "e2",
            "at": "2026-12-09T09:30:00Z",
            "discrepancy_id": did,
            "action": "resolved",
            "actor": "person:reviewer",
            "note": None,
            "value": "rubber",
            "fingerprint": "plastic|rubber",
        },
    ]
    if with_reopened:
        events.append(
            {
                "event_id": "e3",
                "at": "2026-12-09T09:45:00Z",
                "discrepancy_id": did,
                "action": "reopened",
                "actor": "rule:detector",
                "note": None,
                "value": None,
                "fingerprint": "metal|plastic",
            }
        )
    return fl.Ledger(runs=runs, observations=observations, events=events), did


def _detect(with_reopened):
    ledger, did = build_ledger(with_reopened)
    result = discrepancy_detector.detect(
        ledger,
        {"s": "h"},
        now="2026-12-09T11:00:00Z",
        repo_root=str(_tool_root()),
    )
    return result, did


CASE_KEY = "attribute|decision|case|material"


def _claim(result, key):
    matches = [c for c in field(result, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def _value_conflict(result):
    matches = [
        d
        for d in field(result, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(matches) == 1, matches
    return matches[0]


def test_unstable_only_for_entities_not_echoes():
    result, _ = _detect(True)
    unstable = [
        field(d, "claim_key")
        for d in field(result, "discrepancies")
        if field(d, "kind") == "unstable"
    ]
    assert unstable == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]
    assert "attribute|risk|delay|cost" not in unstable
    assert "relationship|action_item|plan|raised_by|person|bo" not in unstable
    assert "relationship|action_item|plan|informs|person|cyrus" not in unstable


def test_reopened_resolution_no_longer_counts():
    result, did = _detect(True)
    assert field(_claim(result, CASE_KEY), "current_value") == "plastic"
    vc = _value_conflict(result)
    assert field(vc, "discrepancy_id") == did
    assert field(vc, "status") == "open"
    for ev in field(result, "new_events"):
        assert field(ev, "discrepancy_id") != did


def test_without_reopened_resolution_holds():
    result, did = _detect(False)
    vc = _value_conflict(result)
    assert field(vc, "discrepancy_id") == did
    assert field(vc, "status") == "resolved"
    assert field(_claim(result, CASE_KEY), "current_value") == "rubber"