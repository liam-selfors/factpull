# hotdocs-criterion: sha256:52594b9c6277b30e19b566a036a4fc3ab45f00709d5c4860abd4a627490ae359
import hashlib
import importlib.util
import json
import sys
import types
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
    for p in Path(discrepancy_detector.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _load_fact_ledger():
    gen = _gen_dir()
    if gen is None:
        return None
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    try:
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join([
        "attribute",
        fact["entity_type"],
        _normalize(fact["entity_name"]),
        _normalize(fact["attribute"]),
    ])


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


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


def _make_ledger(runs, observations, events):
    fl = _load_fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        try:
            return fl.Ledger(runs=runs, observations=observations, events=events)
        except Exception:
            pass
    return types.SimpleNamespace(runs=runs, observations=observations, events=events)


def _build():
    rid = _run_id("box.mbox", "h1", "m", "p", 1, "d1")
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
    key = _claim_key(f1)
    o1 = {
        "observation_id": _observation_id(rid, f1),
        "run_id": rid,
        "claim_key": key,
        "fact": f1,
        "message_id": "a",
    }
    o2 = {
        "observation_id": _observation_id(rid, f2),
        "run_id": rid,
        "claim_key": _claim_key(f2),
        "fact": f2,
        "message_id": "b",
    }
    ledger = _make_ledger([run], [o1, o2], [])
    return ledger, key


def _claim(detection, key):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    return claims[0]


def _detect(said):
    ledger, key = _build()
    kwargs = {"now": "2026-12-20T11:00:00Z", "said": said}
    gen = _gen_dir()
    if gen is not None:
        kwargs["repo_root"] = str(gen.parent)
    det = discrepancy_detector.detect(ledger, {"box.mbox": "h1"}, **kwargs)
    return det, key


def test_later_said_time_wins_over_later_position():
    said = {
        "box.mbox": {
            "a": ["2024-03-04T10:00:00Z", "time", "pA"],
            "b": ["2024-01-15T09:00:00Z", "time", "pA"],
        }
    }
    det, key = _detect(said)
    claim = _claim(det, key)
    assert field(claim, "current_value") == "2000"

    matches = [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == key and field(d, "kind") == "superseded"
    ]
    assert len(matches) == 1
    d = matches[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "discrepancy_id") == discrepancy_detector.discrepancy_id("superseded", key)


def test_same_said_time_later_position_counts():
    said = {
        "box.mbox": {
            "a": ["2024-03-04T10:00:00Z", "time", "pA"],
            "b": ["2024-03-04T10:00:00Z", "time", "pA"],
        }
    }
    det, key = _detect(said)
    assert field(_claim(det, key), "current_value") == "1000"


def test_without_said_later_position_counts():
    det, key = _detect(None)
    assert field(_claim(det, key), "current_value") == "1000"