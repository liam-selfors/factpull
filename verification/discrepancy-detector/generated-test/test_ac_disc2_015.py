# hotdocs-criterion: sha256:3a689ff717e7209869bfd847fd46d74bbea5f96410f51cd93c343db2b81a0d7b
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
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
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
    rid = fl.run_id("box.mbox", "h1", "m", "p", 1, "d1")
    run = {
        "run_id": rid,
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
    ck = fl.claim_key(f1)
    o1 = {
        "observation_id": fl.observation_id(rid, f1),
        "run_id": rid,
        "claim_key": ck,
        "fact": f1,
        "message_id": "a",
    }
    o2 = {
        "observation_id": fl.observation_id(rid, f2),
        "run_id": rid,
        "claim_key": fl.claim_key(f2),
        "fact": f2,
        "message_id": "b",
    }
    ledger = fl.Ledger(runs=[run], observations=[o1, o2], events=[])
    return ledger, ck


def _detect(said):
    ledger, ck = _build()
    det = discrepancy_detector.detect(
        ledger, {"box.mbox": "h1"}, now="2026-12-20T11:00:00Z", said=said
    )
    return det, ck


def _claim(det, ck):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == ck]
    assert len(matches) == 1
    return matches[0]


def test_earlier_sent_message_later_in_file_does_not_win():
    said = {"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time", "pA"],
        "b": ["2024-01-15T09:00:00Z", "time", "pA"],
    }}
    det, ck = _detect(said)
    claim = _claim(det, ck)
    assert field(claim, "current_value") == "2000"
    sup = [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == ck and field(d, "kind") == "superseded"
    ]
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["1000", "2000"]


def test_same_time_later_position_counts():
    said = {"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time", "pA"],
        "b": ["2024-03-04T10:00:00Z", "time", "pA"],
    }}
    det, ck = _detect(said)
    assert field(_claim(det, ck), "current_value") == "1000"


def test_without_said_later_position_counts():
    det, ck = _detect(None)
    assert field(_claim(det, ck), "current_value") == "1000"