# hotdocs-criterion: sha256:4844dfe154f09bf916f9a74eea971c7571e188b8ad6b6c5361af09d39300000b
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


def _fact_ledger_path(repo_root):
    base = Path(repo_root) / "gen" / "fact-ledger"
    if not base.is_dir():
        gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
        base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    return flat if flat.is_file() else base / "fact_ledger" / "__init__.py"


def _fact_ledger(repo_root):
    path = _fact_ledger_path(repo_root).resolve()
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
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


def _build(fl):
    r1_id = fl.run_id("box.mbox", "h1", "m", "p", 1, "d1")
    run = {
        "run_id": r1_id,
        "kind": "extract",
        "source_id": "box.mbox",
        "content_hash": "h1",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-20T10:00:00Z",
    }
    observations = []
    for message_id, value, start in (("a", "2000", 100), ("b", "1000", 900)):
        fact = _fact(value, start)
        observations.append({
            "observation_id": fl.observation_id(r1_id, fact),
            "run_id": r1_id,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": message_id,
        })
    ledger = fl.Ledger(runs=[run], observations=observations, events=[])
    return ledger, observations[0]["claim_key"]


def _claim(detection, key):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    return claims[0]


def test_ac_disc2_015_said_time_orders_statements_before_position():
    repo_root = os.getcwd()
    fl = _fact_ledger(repo_root)
    ledger, key = _build(fl)
    current = {"box.mbox": "h1"}
    now = "2026-12-20T11:00:00Z"

    said = {"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time", "pA"],
        "b": ["2024-01-15T09:00:00Z", "time", "pA"],
    }}
    detection = discrepancy_detector.detect(ledger, current, now=now, said=said, repo_root=repo_root)
    claim = _claim(detection, key)
    assert field(claim, "current_value") == "2000"
    matches = [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == "superseded"
    ]
    assert len(matches) == 1
    assert field(matches[0], "status") == "accepted"
    assert list(field(matches[0], "values")) == ["1000", "2000"]

    said_same = {"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time", "pA"],
        "b": ["2024-03-04T10:00:00Z", "time", "pA"],
    }}
    detection = discrepancy_detector.detect(ledger, current, now=now, said=said_same, repo_root=repo_root)
    assert field(_claim(detection, key), "current_value") == "1000"

    detection = discrepancy_detector.detect(ledger, current, now=now, said=None, repo_root=repo_root)
    assert field(_claim(detection, key), "current_value") == "1000"