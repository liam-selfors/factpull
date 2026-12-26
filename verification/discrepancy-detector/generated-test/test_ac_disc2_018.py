# hotdocs-criterion: sha256:f7469825cec63f7c581beae3bef132d62b0c5d9c078ea5f234a02a6dc787b793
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
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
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


def _run(fl, run_name, source_id, content_hash):
    return {
        "run_id": run_name,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + run_name,
        "started_at": "2026-12-20T10:00:00Z",
    }


def test_ac_disc2_018_resolved_value_stands_without_conflict(tmp_path):
    fl = _fact_ledger()

    r1 = _run(fl, "r1", "a", "ha")
    r2 = _run(fl, "r2", "b", "hb")

    f1 = _fact("a", "1000")
    f2 = _fact("b", "2000")
    key = fl.claim_key(f1)
    assert key == fl.claim_key(f2)

    o1 = {
        "observation_id": fl.observation_id("r1", f1),
        "run_id": "r1",
        "claim_key": key,
        "fact": f1,
        "message_id": "a1",
    }
    o2 = {
        "observation_id": fl.observation_id("r2", f2),
        "run_id": "r2",
        "claim_key": key,
        "fact": f2,
        "message_id": "b1",
    }

    vc_id = discrepancy_detector.discrepancy_id("value_conflict", key)
    event = {
        "event_id": "e-resolved-1",
        "at": "2026-12-20T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "1500",
        "fingerprint": None,
    }

    ledger = fl.Ledger(runs=[r1, r2], observations=[o1, o2], events=[event])

    said = {
        "a": {"a1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-05-01T10:00:00Z", "time", "pA"]},
    }

    result = discrepancy_detector.detect(
        ledger,
        {"a": "ha", "b": "hb"},
        now="2026-12-20T13:00:00Z",
        said=said,
        repo_root=str(tmp_path),
    )

    claims = [c for c in field(result, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    assert field(claims[0], "current_value") == "1500"

    # No value_conflict is detected now (a change over time by one speaker).
    vc = [
        d for d in field(result, "discrepancies")
        if field(d, "discrepancy_id") == vc_id
    ]
    assert vc == []

    new_for_vc = [
        e for e in field(result, "new_events")
        if field(e, "discrepancy_id") == vc_id
    ]
    assert new_for_vc == []