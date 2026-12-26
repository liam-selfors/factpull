# hotdocs-criterion: sha256:9e8a31a487d07c674613448ef0914e953b51d322ddbbd7d3d089b533248da9e3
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


def _fact_ledger():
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


def _fact(value, quote):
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
            "source_id": None,
            "location": {"start": 0, "end": len(quote)},
            "quote": quote,
            "confidence": 0.9,
        },
    }


def test_ac_disc2_018_resolved_value_stands_without_detected_conflict():
    fl = _fact_ledger()
    root = str(_tool_root())

    started = "2026-12-20T10:00:00Z"
    r1_id = fl.run_id("a", "ha", "m", "p", 1, "da")
    r2_id = fl.run_id("b", "hb", "m", "p", 1, "db")
    runs = [
        {
            "run_id": r1_id,
            "kind": "extract",
            "source_id": "a",
            "content_hash": "ha",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "da",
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
            "output_digest": "db",
            "started_at": started,
        },
    ]

    f1 = _fact("1000", "q")
    f1["evidence"]["source_id"] = "a"
    f2 = _fact("2000", "q")
    f2["evidence"]["source_id"] = "b"
    key = fl.claim_key(f1)
    assert key == fl.claim_key(f2)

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
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-05-01T10:00:00Z", "time", "pA"]},
    }

    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-20T13:00:00Z", said=said, repo_root=root
    )

    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    assert field(claims[0], "current_value") == "1500"

    for ev in field(detection, "new_events"):
        assert field(ev, "discrepancy_id") != did