# hotdocs-criterion: sha256:115ec8be0a5fe19ef02b7b874cdf71f2e34e1eb773bddcf1d24c831683fb0904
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


def _ledger():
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
    observations = [
        {"observation_id": "o1", "run_id": "r1", "claim_key": fl.claim_key(f1), "fact": f1, "message_id": "a"},
        {"observation_id": "o2", "run_id": "r1", "claim_key": fl.claim_key(f2), "fact": f2, "message_id": "b"},
    ]
    return fl.Ledger(runs=[run], observations=observations, events=[]), fl.claim_key(f1)


def _claim(detection, key):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    return claims[0]


CURRENT = {"box.mbox": "h1"}
NOW = "2026-12-20T11:00:00Z"


def test_said_time_order_beats_file_position():
    ledger, key = _ledger()
    said = {"box.mbox": {"a": ["2024-03-04T10:00:00Z", "time", "pA"],
                         "b": ["2024-01-15T09:00:00Z", "time", "pA"]}}
    det = discrepancy_detector.detect(ledger, CURRENT, now=NOW, said=said)
    assert field(_claim(det, key), "current_value") == "2000"
    found = [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == "superseded"
    ]
    assert len(found) == 1
    assert field(found[0], "status") == "accepted"
    assert list(field(found[0], "values")) == ["1000", "2000"]


def test_same_said_time_later_position_counts():
    ledger, key = _ledger()
    said = {"box.mbox": {"a": ["2024-03-04T10:00:00Z", "time", "pA"],
                         "b": ["2024-03-04T10:00:00Z", "time", "pA"]}}
    det = discrepancy_detector.detect(ledger, CURRENT, now=NOW, said=said)
    assert field(_claim(det, key), "current_value") == "1000"


def test_without_said_later_position_counts():
    ledger, key = _ledger()
    det = discrepancy_detector.detect(ledger, CURRENT, now=NOW, said=None)
    assert field(_claim(det, key), "current_value") == "1000"