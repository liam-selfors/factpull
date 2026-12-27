# hotdocs-criterion: sha256:1aa65e82966e7c4a85de0621c18acd0d4f5edb7c7b54d0df300396fcaa04a0d9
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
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


def _fact(value, start):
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
            "source_id": "box.mbox",
            "location": {"start": start},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _build():
    fl = _fact_ledger()
    run = {
        "run_id": "r1",
        "kind": "extract",
        "source_id": "box.mbox",
        "content_hash": "h1",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-20T10:00:00Z",
    }
    f1 = _fact("2000", 100)
    f2 = _fact("1000", 900)
    key = fl.claim_key(f1)
    assert fl.claim_key(f2) == key
    observations = [
        {"observation_id": "o1", "run_id": "r1", "claim_key": key, "fact": f1, "message_id": "a"},
        {"observation_id": "o2", "run_id": "r1", "claim_key": key, "fact": f2, "message_id": "b"},
    ]
    ledger = fl.Ledger(runs=[run], observations=observations, events=[])
    return ledger, key


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1
    return matches[0]


def test_ac_disc2_015_sent_time_orders_before_file_position():
    ledger, key = _build()
    current = {"box.mbox": "h1"}
    said = {
        "box.mbox": {
            "a": ["2024-03-04T10:00:00Z", "time", "pA"],
            "b": ["2024-01-15T09:00:00Z", "time", "pA"],
        }
    }
    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-20T11:00:00Z", said=said
    )
    claim = _claim(detection, key)
    assert field(claim, "current_value") == "2000"

    sup = [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == "superseded"
    ]
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["1000", "2000"]


def test_ac_disc2_015_same_time_later_position_counts():
    ledger, key = _build()
    current = {"box.mbox": "h1"}
    said = {
        "box.mbox": {
            "a": ["2024-03-04T10:00:00Z", "time", "pA"],
            "b": ["2024-03-04T10:00:00Z", "time", "pA"],
        }
    }
    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-20T11:00:00Z", said=said
    )
    claim = _claim(detection, key)
    assert field(claim, "current_value") == "1000"


def test_ac_disc2_015_without_said_later_position_counts():
    ledger, key = _build()
    current = {"box.mbox": "h1"}
    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-20T11:00:00Z", said=None
    )
    claim = _claim(detection, key)
    assert field(claim, "current_value") == "1000"