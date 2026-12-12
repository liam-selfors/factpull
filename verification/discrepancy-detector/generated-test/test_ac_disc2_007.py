# hotdocs-criterion: sha256:0555dab348b87b061fb9639e4d824c84ddff1c061aa2e876925ba48e97a18ad2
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


def _tool_root():
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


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


def build_ledger(include_reopened):
    fl = _fact_ledger()
    rid1 = fl.run_id("s", "h", "m", "p", 1, "d1")
    rid2 = fl.run_id("s", "h", "m", "p", 2, "d2")
    runs = [
        {
            "run_id": rid1, "kind": "extract", "source_id": "s", "content_hash": "h",
            "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d1",
            "started_at": "2026-12-09T10:00:00Z",
        },
        {
            "run_id": rid2, "kind": "extract", "source_id": "s", "content_hash": "h",
            "model": "m", "prompt_version": "p", "pass_no": 2, "output_digest": "d2",
            "started_at": "2026-12-09T10:00:01Z",
        },
    ]

    a7_fact = entity("person", "Cy")
    a7_fact["entity_key"] = "entity|person|cyrus"
    a10_fact = relationship("action_item", "Plan", "informs", "person", "Cyrus")
    a10_fact["target_key"] = "entity|person|cy"

    specs = [
        ("a1", rid1, entity("risk", "Delay"), {}),
        ("a2", rid1, attribute("risk", "Delay", "cost", "5k"), {}),
        ("a3", rid1, relationship("action_item", "Plan", "owned_by", "person", "Ada"), {}),
        ("a4", rid2, relationship("action_item", "Plan", "owned_by", "person", "Ada"), {}),
        ("a5", rid1, relationship("action_item", "Plan", "raised_by", "person", "Bo"), {}),
        ("a6", rid1, entity("person", "Bo"), {}),
        ("a7", rid1, a7_fact, {"entity_key": "entity|person|cyrus"}),
        ("a8", rid1, entity("person", "Cyrus"), {}),
        ("a9", rid2, entity("person", "Cyrus"), {}),
        ("a10", rid1, a10_fact, {"target_key": "entity|person|cy"}),
        ("b1", rid1, attribute("decision", "Case", "material", "plastic"), {}),
        ("b2", rid2, attribute("decision", "Case", "material", "rubber"), {}),
    ]
    observations = []
    ids = {}
    for name, rid, fact, extra in specs:
        oid = fl.observation_id(rid, fact)
        ids[name] = oid
        obs = {
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        obs.update(extra)
        observations.append(obs)

    did = discrepancy_detector.discrepancy_id("value_conflict", "attribute|decision|case|material")
    events = [
        {
            "event_id": "e000000000000001", "at": "2026-12-09T09:00:00Z",
            "discrepancy_id": did, "action": "opened", "actor": "rule:detector",
            "note": None, "value": None, "fingerprint": "plastic|rubber",
        },
        {
            "event_id": "e000000000000002", "at": "2026-12-09T09:30:00Z",
            "discrepancy_id": did, "action": "resolved", "actor": "person:liam",
            "note": None, "value": "rubber", "fingerprint": "plastic|rubber",
        },
    ]
    if include_reopened:
        events.append(
            {
                "event_id": "e000000000000003", "at": "2026-12-09T09:45:00Z",
                "discrepancy_id": did, "action": "reopened", "actor": "rule:detector",
                "note": None, "value": None, "fingerprint": "metal|plastic",
            }
        )
    return fl.Ledger(runs=runs, observations=observations, events=events), did


def run_detect(include_reopened):
    ledger, did = build_ledger(include_reopened)
    det = discrepancy_detector.detect(
        ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root())
    )
    return det, did


def claim_by_key(det, key):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, key
    return matches[0]


CASE_KEY = "attribute|decision|case|material"


def test_unstable_suppression_and_reopened_resolution():
    det, did = run_detect(include_reopened=True)
    discs = field(det, "discrepancies")

    unstable = [d for d in discs if field(d, "kind") == "unstable"]
    assert [field(d, "claim_key") for d in unstable] == [
        "entity|risk|delay",
        "entity|person|bo",
        "entity|person|cy",
    ]
    unstable_keys = {field(d, "claim_key") for d in unstable}
    assert "attribute|risk|delay|cost" not in unstable_keys
    assert "relationship|action_item|plan|raised_by|person|bo" not in unstable_keys
    assert "relationship|action_item|plan|informs|person|cyrus" not in unstable_keys

    case = claim_by_key(det, CASE_KEY)
    assert field(case, "current_value") == "plastic"

    vc = [
        d for d in discs
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(vc) == 1
    assert field(vc[0], "discrepancy_id") == did
    assert field(vc[0], "status") == "open"

    for ev in field(det, "new_events"):
        assert field(ev, "discrepancy_id") != did


def test_without_reopened_event_resolution_holds():
    det, did = run_detect(include_reopened=False)
    discs = field(det, "discrepancies")
    vc = [
        d for d in discs
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == CASE_KEY
    ]
    assert len(vc) == 1
    assert field(vc[0], "discrepancy_id") == did
    assert field(vc[0], "status") == "resolved"
    case = claim_by_key(det, CASE_KEY)
    assert field(case, "current_value") == "rubber"