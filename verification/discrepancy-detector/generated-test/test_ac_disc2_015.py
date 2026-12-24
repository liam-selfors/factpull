# hotdocs-criterion: sha256:e4bea57f699a2ef3249aefbc2048798ea4bc6f2b10272494a14cb8964d9628cc
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _fact_ledger():
    try:
        gen = next(
            p for p in Path(discrepancy_detector.__file__).resolve().parents
            if p.name == "gen"
        )
    except StopIteration:
        return None
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _claim_key_local(fact):
    def norm(t):
        if t is None:
            return ""
        return " ".join(str(t).casefold().split())
    return "|".join(["attribute", fact["entity_type"], norm(fact["entity_name"]), norm(fact["attribute"])])


def _build(fl):
    source = "box.mbox"
    if fl is not None:
        r1_id = fl.run_id(source, "h1", "m", "p", 1, "d1")
    else:
        r1_id = _sha16("|".join([source, "h1", "m", "p", "1", "d1"]))
    run = {
        "run_id": r1_id,
        "kind": "extract",
        "source_id": source,
        "content_hash": "h1",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-20T10:00:00Z",
    }

    def make_obs(message_id, start, value):
        fact = {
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
                "source_id": source,
                "location": {"start": start},
                "quote": "q",
                "confidence": 0.9,
            },
        }
        if fl is not None:
            key = fl.claim_key(fact)
            oid = fl.observation_id(r1_id, fact)
        else:
            key = _claim_key_local(fact)
            oid = _sha16(r1_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
        return {
            "observation_id": oid,
            "run_id": r1_id,
            "claim_key": key,
            "fact": fact,
            "message_id": message_id,
        }

    o1 = make_obs("a", 100, "2000")
    o2 = make_obs("b", 900, "1000")
    if fl is not None:
        ledger = fl.Ledger(runs=[run], observations=[o1, o2], events=[])
    else:
        ledger = SimpleNamespace(runs=[run], observations=[o1, o2], events=[])
    return ledger, o1["claim_key"]


def _claim(detection, key):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(claims) == 1
    return claims[0]


def test_ac_disc2_015_said_time_orders_before_position(tmp_path):
    fl = _fact_ledger()
    ledger, key = _build(fl)
    current = {"box.mbox": "h1"}
    now = "2026-12-20T11:00:00Z"

    said1 = {"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time", "pA"],
        "b": ["2024-01-15T09:00:00Z", "time", "pA"],
    }}
    det = discrepancy_detector.detect(ledger, current, now=now, said=said1, repo_root=str(tmp_path))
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

    said2 = {"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time", "pA"],
        "b": ["2024-03-04T10:00:00Z", "time", "pA"],
    }}
    det2 = discrepancy_detector.detect(ledger, current, now=now, said=said2, repo_root=str(tmp_path))
    assert field(_claim(det2, key), "current_value") == "1000"

    det3 = discrepancy_detector.detect(ledger, current, now=now, said=None, repo_root=str(tmp_path))
    assert field(_claim(det3, key), "current_value") == "1000"