# hotdocs-criterion: sha256:cfc96ec69d3d278dd63c982ab03067e571367014cbe8924fd8aa057ed1800e11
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


def _gen_dir():
    return next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )


def _load_fact_ledger():
    gen = _gen_dir()
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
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
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _run(fact_ledger, source_id, content_hash):
    rid = fact_ledger.run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + source_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


def _observation(fact_ledger, run, fact, message_id):
    return {
        "observation_id": fact_ledger.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fact_ledger.claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def test_ac_disc2_018_resolved_value_stands_without_detected_conflict():
    fact_ledger = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)

    r1 = _run(fact_ledger, "a", "ha")
    r2 = _run(fact_ledger, "b", "hb")
    f1 = _fact("a", "1000")
    f2 = _fact("b", "2000")
    o1 = _observation(fact_ledger, r1, f1, "a1")
    o2 = _observation(fact_ledger, r2, f2, "b1")
    key = fact_ledger.claim_key(f1)
    assert key == fact_ledger.claim_key(f2)

    vc_id = discrepancy_detector.discrepancy_id("value_conflict", key)
    event = {
        "event_id": "e000000000000001",
        "at": "2026-12-20T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": "1500",
        "fingerprint": None,
    }

    ledger = fact_ledger.Ledger(runs=[r1, r2], observations=[o1, o2], events=[event])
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
        repo_root=repo_root,
    )

    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    assert field(claims[0], "current_value") == "1500"

    new_events = field(detection, "new_events")
    assert [e for e in new_events if field(e, "discrepancy_id") == vc_id] == []