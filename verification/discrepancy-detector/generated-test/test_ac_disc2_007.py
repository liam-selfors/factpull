# hotdocs-criterion: sha256:d2d775017a1a3d7519d1305b4f90e380c2db448858ff9ae6034922752ac1f8ae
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
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _load_fact_ledger():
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


EVIDENCE = {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9}


def entity_fact(entity_type, entity_name):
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
        "evidence": dict(EVIDENCE),
    }


def attribute_fact(entity_type, entity_name, attribute, value):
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
        "evidence": dict(EVIDENCE),
    }


def relationship_fact(entity_type, entity_name, relation, target_type, target_name):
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
        "evidence": dict(EVIDENCE),
    }


CASE_KEY = "attribute|decision|case|material"


def build_ledger(fl, with_reopened):
    r1_id = fl.run_id("s", "h", "m", "p", 1, "d1")
    r2_id = fl.run_id("s", "h", "m", "p", 2, "d2")
    runs = [
        {
            "run_id": r1_id,
            "kind": "extract",
            "source_id": "s",
            "content_hash": "h",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "d1",
            "started_at": "2026-12-09T10:00:00Z",
        },
        {
            "run_id": r2_id,
            "kind": "extract",
            "source_id": "s",
            "content_hash": "h",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 2,
            "output_digest": "d2",
            "started_at": "2026-12-09T10:00:01Z",
        },
    ]

    a7_fact = entity_fact("person", "Cy")
    a7_fact["entity_key"] = "entity|person|cyrus"
    a10_fact = relationship_fact("action_item", "Plan", "informs", "person", "Cyrus")
    a10_fact["target_key"] = "entity|person|cy"

    specs = [
        (r1_id, entity_fact("risk", "Delay"), {}),  # a1
        (r1_id, attribute_fact("risk", "Delay", "cost", "5k"), {}),  # a2
        (r1_id, relationship_fact("action_item", "Plan", "owned_by", "person", "Ada"), {}),  # a3
        (r2_id, relationship_fact("action_item", "Plan", "owned_by", "person", "Ada"), {}),  # a4
        (r1_id, relationship_fact("action_item", "Plan", "raised_by", "person", "Bo"), {}),  # a5
        (r1_id, entity_fact("person", "Bo"), {}),  # a6
        (r1_id, a7_fact, {"entity_key": "entity|person|cyrus"}),  # a7
        (r1_id, entity_fact("person", "Cyrus"), {}),  # a8
        (r2_id, entity_fact("person", "Cyrus"), {}),  # a9
        (r1_id, a10_fact, {"target_key": "entity|person|cy"}),  # a10
        (r1_id, attribute_fact("decision", "Case", "material", "plastic"), {}),  # b1
        (r2_id, attribute_fact("decision", "Case", "material", "rubber"), {}),  # b2
    ]
    observations = []
    for run, fact, extra in specs:
        obs = {
            "observation_id": fl.observation_id(run, fact),
            "run_id": run,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        obs.update(extra)
        observations.append(obs)

    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    events = [
        {
            "event_id": "e000000000000001",
            "at": "2026-12-09T09:00:00Z",
            "discrepancy_id": did,
            "action": "opened",
            "actor": "rule:detector",
            "note": None,
            "value": None,
            "fingerprint": "plastic|rubber",
        },
        {
            "event_id": "e000000000000002",
            "at": "2026-12-09T09:30:00Z",
            "discrepancy_id": did,
            "action": "resolved",
            "actor": "person:liam",
            "note": None,
            "value": "rubber",
            "fingerprint": "plastic|rubber",
        },
    ]
    if with_reopened:
        events.append(
            {
                "event_id": "e000000000000003",
                "at": "2026-12-09T09:45:00Z",
                "discrepancy_id": did,
                "action": "reopened",
                "actor": "rule:detector",
                "note": None,
                "value": None,
                "fingerprint": "metal|plastic",
            }
        )
    return fl.Ledger(runs=runs, observations=observations, events=events)


def _run(with_reopened):
    fl = _load_fact_ledger()
    ledger = build_ledger(fl, with_reopened)
    return discrepancy_detector.detect(
        ledger,
        {"s": "h"},
        now="2026-12-09T11:00:00Z",
        repo_root=str(_tool_root()),
    )


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, key
    return matches[0]


def _discrepancies(detection, kind):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == kind]


def test_unstable_echo_suppression_and_reopened_resolution():
    detection = _run(with_reopened=True)

    unstable = _discrepancies(detection, "unstable")
    assert [field(d, "claim_key") for d in unstable] == [
        "entity|risk|delay",
        "entity|person|bo",
        "entity|person|cy",
    ]
    unstable_keys = {field(d, "claim_key") for d in unstable}
    assert "attribute|risk|delay|cost" not in unstable_keys
    assert "relationship|action_item|plan|raised_by|person|bo" not in unstable_keys
    assert "relationship|action_item|plan|informs|person|cyrus" not in unstable_keys

    assert field(_claim(detection, CASE_KEY), "current_value") == "plastic"

    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    conflicts = [d for d in _discrepancies(detection, "value_conflict") if field(d, "claim_key") == CASE_KEY]
    assert len(conflicts) == 1
    assert field(conflicts[0], "discrepancy_id") == did
    assert field(conflicts[0], "status") == "open"

    for event in field(detection, "new_events"):
        assert field(event, "discrepancy_id") != did


def test_without_reopened_resolution_holds():
    detection = _run(with_reopened=False)

    did = discrepancy_detector.discrepancy_id("value_conflict", CASE_KEY)
    conflicts = [d for d in _discrepancies(detection, "value_conflict") if field(d, "claim_key") == CASE_KEY]
    assert len(conflicts) == 1
    assert field(conflicts[0], "discrepancy_id") == did
    assert field(conflicts[0], "status") == "resolved"
    assert field(_claim(detection, CASE_KEY), "current_value") == "rubber"