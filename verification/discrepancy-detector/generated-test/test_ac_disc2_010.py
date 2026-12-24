# hotdocs-criterion: sha256:bb92450eadcb30c52f4862c4c489827478b3f11b44727bbfe8a872623e353c7a
import hashlib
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


def _tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fact_ledger(repo_root):
    candidates = []
    rr = Path(repo_root) / "gen" / "fact-ledger"
    if rr.is_dir():
        candidates.append(rr)
    candidates.append(_tool_root() / "gen" / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), "fact_ledger")
    raise AssertionError("fact-ledger module not found")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _fact(kind, entity_type, entity_name, attribute=None, value=None, value_type=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": "m", "location": None, "quote": "q", "confidence": 0.9},
    }


def test_ac_disc2_010_cross_source_findings():
    repo_root = str(_tool_root())
    fl = _load_fact_ledger(repo_root)

    rid = fl.run_id("m", "h", "m", "p", 1, "d1")
    run = {
        "run_id": rid,
        "kind": "extract",
        "source_id": "m",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-01T00:00:00Z",
    }
    f1 = _fact("attribute", "decision", "Case", "material", "Plastic", "string")
    f2 = _fact("entity", "risk", "Delay")
    f3 = _fact("entity", "decision", "Case")
    observations = []
    for f in (f1, f2, f3):
        observations.append({
            "observation_id": fl.observation_id(rid, f),
            "run_id": rid,
            "claim_key": fl.claim_key(f),
            "fact": f,
            "message_id": None,
        })
    y1, y2, y3 = (o["observation_id"] for o in observations)
    ledger = fl.Ledger(runs=[run], observations=observations, events=[])

    K = "attribute|decision|case|material"
    assert fl.claim_key(f1) == K
    now = "2026-12-12T10:00:00Z"
    cross = [
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "choice", "value": "rubber", "confidence": 0.9},
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "item", "value": "x", "confidence": 0.8},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "choice",
         "value": "rubber", "confidence": 0.9},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 2, "column": "choice",
         "value": "metal", "confidence": 0.9},
        {"claim_key": "entity|x|missing", "source_id": "s", "entity": "t", "row": 1, "column": "c", "value": "v", "confidence": 0.9},
        {"claim_key": "entity|risk|delay", "source_id": "sources/plan.csv", "entity": "plan", "row": 3, "column": "status", "value": "none",
         "confidence": 0.9},
    ]

    det = discrepancy_detector.detect(ledger, {"m": "h"}, now=now, cross_source=cross, repo_root=repo_root)
    discs = list(field(det, "discrepancies"))
    assert len(discs) == 3

    for d in discs:
        assert field(d, "kind") == "cross_source"
        assert field(d, "status") == "open"
        assert field(d, "opened_at") == now

    d1, d2, d3 = discs
    id1 = discrepancy_detector.discrepancy_id("cross_source", K + "||sources/spec.csv#spec:1")
    assert id1 == _sha16("cross_source|" + K + "||sources/spec.csv#spec:1")
    assert field(d1, "claim_key") == K
    assert field(d1, "discrepancy_id") == id1
    assert list(field(d1, "values")) == ['decision "Case": material = plastic', "spec row 1: choice = rubber"]
    assert list(field(d1, "observation_ids")) == [y1]
    assert list(field(d1, "source_ids")) == ["m", "sources/spec.csv"]
    assert field(d1, "suggested_check") == (
        'The conversations say decision "Case": material = plastic; sources/spec.csv row 1 has choice = "rubber". '
        "Check which is right and correct the other."
    )

    id2 = discrepancy_detector.discrepancy_id("cross_source", "entity|decision|case||sources/spec.csv#spec:2")
    assert field(d2, "claim_key") == "entity|decision|case"
    assert field(d2, "discrepancy_id") == id2
    assert list(field(d2, "values")) == ['decision "Case"', "spec row 2: choice = metal"]
    assert list(field(d2, "observation_ids")) == [y3]
    assert list(field(d2, "source_ids")) == ["m", "sources/spec.csv"]
    assert field(d2, "suggested_check") == (
        'The conversations say decision "Case"; sources/spec.csv row 2 has choice = "metal". '
        "Check which is right and correct the other."
    )

    id3 = discrepancy_detector.discrepancy_id("cross_source", "entity|risk|delay||sources/plan.csv#plan:3")
    assert field(d3, "claim_key") == "entity|risk|delay"
    assert field(d3, "discrepancy_id") == id3
    assert list(field(d3, "values")) == ["plan row 3: status = none", 'risk "Delay"']
    assert list(field(d3, "observation_ids")) == [y2]
    assert list(field(d3, "source_ids")) == ["m", "sources/plan.csv"]
    assert field(d3, "suggested_check") == (
        'The conversations say risk "Delay"; sources/plan.csv row 3 has status = "none". '
        "Check which is right and correct the other."
    )

    events = list(field(det, "new_events"))
    assert len(events) == 3
    expected_ids = [id1, id2, id3]
    for ev, did, d in zip(events, expected_ids, discs):
        assert field(ev, "action") == "opened"
        assert field(ev, "discrepancy_id") == did
        assert field(ev, "actor") == "rule:detector"
        assert field(ev, "at") == now
        assert field(ev, "fingerprint") == "|".join(field(d, "values"))
        assert field(ev, "event_id") == _sha16(did + "|opened|" + now)