# hotdocs-criterion: sha256:6a6a0305a91c38fded63cf66306fda2d5fce2a1e0d6ac715eee972e3a387bb01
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


def _fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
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


def _did(kind, key):
    return hashlib.sha256((kind + "|" + key).encode("utf-8")).hexdigest()[:16]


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
    fl = _fact_ledger()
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
        "started_at": "2026-12-01T09:00:00Z",
    }
    facts = [
        _fact("attribute", "decision", "Case", "material", "Plastic", "string"),
        _fact("entity", "risk", "Delay"),
        _fact("entity", "decision", "Case"),
    ]
    observations = []
    for f in facts:
        observations.append({
            "observation_id": fl.observation_id(rid, f),
            "run_id": rid,
            "claim_key": fl.claim_key(f),
            "fact": f,
            "message_id": None,
        })
    y1_id = observations[0]["observation_id"]
    y2_id = observations[1]["observation_id"]
    y3_id = observations[2]["observation_id"]
    ledger = fl.Ledger(runs=[run], observations=observations, events=[])

    K = "attribute|decision|case|material"
    assert observations[0]["claim_key"] == K

    cross = [
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "choice",
         "value": "rubber", "confidence": 0.9},
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "item",
         "value": "x", "confidence": 0.8},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 1,
         "column": "choice", "value": "rubber", "confidence": 0.9},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 2,
         "column": "choice", "value": "metal", "confidence": 0.9},
        {"claim_key": "entity|x|missing", "source_id": "s", "entity": "t", "row": 1, "column": "c",
         "value": "v", "confidence": 0.9},
        {"claim_key": "entity|risk|delay", "source_id": "sources/plan.csv", "entity": "plan", "row": 3,
         "column": "status", "value": "none", "confidence": 0.9},
    ]

    det = discrepancy_detector.detect(
        ledger, {"m": "h"}, now="2026-12-12T10:00:00Z", cross_source=cross,
        repo_root=str(_tool_root()),
    )

    discs = list(field(det, "discrepancies"))
    assert len(discs) == 3
    for d in discs:
        assert field(d, "kind") == "cross_source"
        assert field(d, "status") == "open"

    first, second, third = discs

    assert field(first, "claim_key") == K
    expected_id = _did("cross_source", K + "||sources/spec.csv#spec:1")
    assert field(first, "discrepancy_id") == expected_id
    assert field(first, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "cross_source", K + "||sources/spec.csv#spec:1")
    assert list(field(first, "values")) == ['decision "Case": material = plastic', "spec row 1: choice = rubber"]
    assert list(field(first, "observation_ids")) == [y1_id]
    assert list(field(first, "source_ids")) == ["m", "sources/spec.csv"]
    assert field(first, "suggested_check") == (
        'The conversations say decision "Case": material = plastic; sources/spec.csv row 1 has '
        'choice = "rubber". Check which is right and correct the other.'
    )

    assert field(second, "claim_key") == "entity|decision|case"
    assert list(field(second, "values")) == ['decision "Case"', "spec row 2: choice = metal"]

    assert field(third, "claim_key") == "entity|risk|delay"
    assert list(field(third, "values")) == ["plan row 3: status = none", 'risk "Delay"']

    events = list(field(det, "new_events"))
    assert len(events) == 3
    for e in events:
        assert field(e, "action") == "opened"
    assert [field(e, "discrepancy_id") for e in events] == [field(d, "discrepancy_id") for d in discs]