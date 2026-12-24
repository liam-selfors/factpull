# hotdocs-criterion: sha256:0d4179326389272b0fa93594f58f78d8eca9bb7e30ab62a80e19fa17fde08664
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
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _attr_fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }


def test_ac_disc2_018_resolved_value_outlives_its_conflict(tmp_path):
    fl = _load_fact_ledger()

    started = "2026-12-20T10:00:00Z"
    r1_id = fl.run_id("a", "ha", "m", "p", 1, "d-a")
    r2_id = fl.run_id("b", "hb", "m", "p", 1, "d-b")
    runs = [
        {
            "run_id": r1_id,
            "kind": "extract",
            "source_id": "a",
            "content_hash": "ha",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "d-a",
            "started_at": started,
        },
        {
            "run_id": r2_id,
            "kind": "extract",
            "source_id": "b",
            "content_hash": "hb",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "d-b",
            "started_at": started,
        },
    ]

    f1 = _attr_fact("a", "1000")
    f2 = _attr_fact("b", "2000")
    key = fl.claim_key(f1)
    assert fl.claim_key(f2) == key

    observations = [
        {
            "observation_id": fl.observation_id(r1_id, f1),
            "run_id": r1_id,
            "claim_key": key,
            "fact": f1,
            "message_id": "a1",
        },
        {
            "observation_id": fl.observation_id(r2_id, f2),
            "run_id": r2_id,
            "claim_key": key,
            "fact": f2,
            "message_id": "b1",
        },
    ]

    did = discrepancy_detector.discrepancy_id("value_conflict", key)
    events = [
        {
            "event_id": "e" * 16,
            "at": "2026-12-20T12:00:00Z",
            "discrepancy_id": did,
            "action": "resolved",
            "actor": "person:liam",
            "note": None,
            "value": "1500",
            "fingerprint": None,
        }
    ]

    ledger = fl.Ledger(runs=runs, observations=observations, events=events)
    current = {"a": "ha", "b": "hb"}
    said = {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time"]},
        "b": {"b1": ["2024-05-01T10:00:00Z", "time"]},
    }

    result = discrepancy_detector.detect(
        ledger,
        current,
        now="2026-12-20T13:00:00Z",
        said=said,
        repo_root=str(tmp_path),
    )

    claims = [c for c in field(result, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    assert field(claims[0], "current_value") == "1500"

    for ev in field(result, "new_events"):
        assert field(ev, "discrepancy_id") != did