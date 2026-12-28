# hotdocs-criterion: sha256:852818dd7efb448d2821de4714a2fac96ceb2dc82f3292204df5595eac645d0b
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
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fact_ledger(root):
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


def _fact(source_id, value):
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


def test_ac_disc2_018_resolved_value_stands_without_detected_conflict():
    root = _tool_root()
    fl = _load_fact_ledger(root)

    started = "2026-12-20T10:00:00Z"
    runs = [
        {
            "run_id": "r1",
            "kind": "extract",
            "source_id": "a",
            "content_hash": "ha",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "d1",
            "started_at": started,
        },
        {
            "run_id": "r2",
            "kind": "extract",
            "source_id": "b",
            "content_hash": "hb",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "d2",
            "started_at": started,
        },
    ]
    f1 = _fact("a", "1000")
    f2 = _fact("b", "2000")
    key = fl.claim_key(f1)
    assert fl.claim_key(f2) == key
    observations = [
        {"observation_id": "o1", "run_id": "r1", "claim_key": key, "fact": f1, "message_id": "a1"},
        {"observation_id": "o2", "run_id": "r2", "claim_key": key, "fact": f2, "message_id": "b1"},
    ]
    vc_id = discrepancy_detector.discrepancy_id("value_conflict", key)
    events = [
        {
            "event_id": "e1",
            "at": "2026-12-20T12:00:00Z",
            "discrepancy_id": vc_id,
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
        ledger,
        current,
        now="2026-12-20T13:00:00Z",
        said=said,
        repo_root=str(root),
    )

    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    assert field(claims[0], "current_value") == "1500"

    for d in field(detection, "discrepancies"):
        assert not (field(d, "discrepancy_id") == vc_id), "value_conflict should not be detected"

    new_events = field(detection, "new_events")
    assert [e for e in new_events if field(e, "discrepancy_id") == vc_id] == []