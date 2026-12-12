# hotdocs-criterion: sha256:05e80b636b2ac2613634421168acf76ea2fc526bc8f0cd81729fec418d6d85d5
import hashlib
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


def _load_fact_ledger():
    base = _tool_root() / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def test_ac_disc2_010_cross_source_findings():
    fl = _load_fact_ledger()
    repo_root = str(_tool_root())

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
        "started_at": "2026-12-01T10:00:00Z",
    }
    evidence = {"source_id": "m", "location": None, "quote": "q", "confidence": 0.9}
    f1 = {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Case",
        "attribute": "material",
        "value": "Plastic",
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": dict(evidence),
    }
    f2 = {
        "kind": "entity",
        "entity_type": "risk",
        "entity_name": "Delay",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": dict(evidence),
    }
    y1 = {
        "observation_id": fl.observation_id(rid, f1),
        "run_id": rid,
        "claim_key": fl.claim_key(f1),
        "fact": f1,
        "message_id": None,
    }
    y2 = {
        "observation_id": fl.observation_id(rid, f2),
        "run_id": rid,
        "claim_key": fl.claim_key(f2),
        "fact": f2,
        "message_id": None,
    }
    ledger = fl.Ledger(runs=[run], observations=[y1, y2], events=[])

    K = "attribute|decision|case|material"
    assert y1["claim_key"] == K
    assert y2["claim_key"] == "entity|risk|delay"

    cross = [
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1,
         "column": "choice", "value": "rubber", "confidence": 0.9},
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1,
         "column": "item", "value": "x", "confidence": 0.8},
        {"claim_key": "entity|x|missing", "source_id": "s", "entity": "t", "row": 1,
         "column": "c", "value": "v", "confidence": 0.9},
        {"claim_key": "entity|risk|delay", "source_id": "sources/plan.csv", "entity": "plan",
         "row": 3, "column": "status", "value": "none", "confidence": 0.9},
    ]

    det = discrepancy_detector.detect(
        ledger, {"m": "h"}, now="2026-12-12T10:00:00Z", cross_source=cross, repo_root=repo_root
    )

    discs = list(field(det, "discrepancies"))
    assert len(discs) == 2
    for d in discs:
        assert field(d, "kind") == "cross_source"
        assert field(d, "status") == "open"

    first, second = discs
    expected_id1 = discrepancy_detector.discrepancy_id("cross_source", K + "||sources/spec.csv#spec:1")
    assert expected_id1 == _sha16("cross_source|" + K + "||sources/spec.csv#spec:1")
    assert field(first, "claim_key") == K
    assert field(first, "discrepancy_id") == expected_id1
    assert list(field(first, "values")) == [
        'decision "Case": material = plastic',
        "spec row 1: choice = rubber",
    ]
    assert list(field(first, "observation_ids")) == [y1["observation_id"]]
    assert list(field(first, "source_ids")) == ["m", "sources/spec.csv"]
    assert field(first, "suggested_check") == (
        'The conversations say decision "Case": material = plastic; sources/spec.csv row 1 has '
        'choice = "rubber". Check which is right and correct the other.'
    )

    assert field(second, "claim_key") == "entity|risk|delay"
    assert list(field(second, "values")) == ["plan row 3: status = none", 'risk "Delay"']

    events = list(field(det, "new_events"))
    assert len(events) == 2
    assert [field(e, "action") for e in events] == ["opened", "opened"]