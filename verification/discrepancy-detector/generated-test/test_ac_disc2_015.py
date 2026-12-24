# hotdocs-criterion: sha256:bc7c36358de0d8cca749376055a95b8e1e727791f398fdfce5aef935c0d0779c
import importlib.util
import os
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


def _repo_root():
    cwd = Path(os.getcwd()).resolve()
    if (cwd / "gen" / "fact-ledger").is_dir():
        return cwd
    return _tool_root()


def _fact_ledger(repo_root):
    base = Path(repo_root) / "gen" / "fact-ledger"
    if (base / "fact_ledger.py").is_file():
        path = base / "fact_ledger.py"
    else:
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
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
    repo_root = _repo_root()
    fl = _fact_ledger(repo_root)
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
    assert ck == fl.claim_key(f2)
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
        "claim_key": ck,
        "fact": f2,
        "message_id": "b",
    }
    ledger = fl.Ledger(runs=[run], observations=[o1, o2], events=[])
    return ledger, ck, str(repo_root)


def _claim(detection, ck):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == ck]
    assert len(matches) == 1
    return matches[0]


def test_said_time_order_beats_file_position():
    ledger, ck, repo_root = _build()
    said = {
        "box.mbox": {
            "a": ["2024-03-04T10:00:00Z", "time"],
            "b": ["2024-01-15T09:00:00Z", "time"],
        }
    }
    det = discrepancy_detector.detect(
        ledger, {"box.mbox": "h1"}, now="2026-12-20T11:00:00Z", said=said, repo_root=repo_root
    )
    claim = _claim(det, ck)
    assert field(claim, "current_value") == "2000"
    sup = [
        d
        for d in field(det, "discrepancies")
        if field(d, "claim_key") == ck and field(d, "kind") == "superseded"
    ]
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["1000", "2000"]


def test_same_said_time_later_position_counts():
    ledger, ck, repo_root = _build()
    said = {
        "box.mbox": {
            "a": ["2024-03-04T10:00:00Z", "time"],
            "b": ["2024-03-04T10:00:00Z", "time"],
        }
    }
    det = discrepancy_detector.detect(
        ledger, {"box.mbox": "h1"}, now="2026-12-20T11:00:00Z", said=said, repo_root=repo_root
    )
    assert field(_claim(det, ck), "current_value") == "1000"


def test_no_said_uses_position():
    ledger, ck, repo_root = _build()
    det = discrepancy_detector.detect(
        ledger, {"box.mbox": "h1"}, now="2026-12-20T11:00:00Z", said=None, repo_root=repo_root
    )
    assert field(_claim(det, ck), "current_value") == "1000"