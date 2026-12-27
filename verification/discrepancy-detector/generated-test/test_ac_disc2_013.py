# hotdocs-criterion: sha256:a007eb9027fb896a281704a7e5bd5f5524e64f49155fd2de8f052f6718741c0f
"""AC-DISC2-013: judged values and value conflicts (R-DISC2-005)."""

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
    return next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    gen = _gen_dir()
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"

MATERIAL = "attribute|decision|case|material"
COLOURS = "attribute|decision|case|colours"
HEIGHT = "attribute|decision|case|height"


def _fact(attribute, value, source_id):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Case",
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def _build_ledger(fl):
    r1 = {
        "run_id": "r1", "kind": "extract", "source_id": "a", "content_hash": "ha",
        "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d1",
        "started_at": STARTED,
    }
    r2 = {
        "run_id": "r2", "kind": "extract", "source_id": "b", "content_hash": "hb",
        "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d2",
        "started_at": STARTED,
    }
    specs = [
        ("o1", "r1", "a", "material", "mostly plastic"),
        ("o2", "r2", "b", "material", "plastic"),
        ("o3", "r1", "a", "colours", "1"),
        ("o4", "r2", "b", "colours", "yellow"),
        ("o5", "r1", "a", "height", "10 cm"),
        ("o6", "r2", "b", "height", "2.5 cm"),
    ]
    observations = []
    for oid, rid, sid, attr, value in specs:
        fact = _fact(attr, value, sid)
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=[r1, r2], observations=observations, events=[])


def _value_conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def test_ac_disc2_013_judgments_and_conflicts():
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)
    ledger = _build_ledger(fl)
    # sanity: claim keys come out as the criterion names them
    assert [o["claim_key"] for o in ledger.observations] == [
        MATERIAL, MATERIAL, COLOURS, COLOURS, HEIGHT, HEIGHT]
    current = {"a": "ha", "b": "hb"}

    judgments = {
        MATERIAL: {"verdict": "same", "value": "Plastic"},
        COLOURS: {"verdict": "different", "value": None},
        HEIGHT: {"verdict": "conflict", "value": None},
    }
    det = discrepancy_detector.detect(ledger, current, now=NOW, judgments=judgments, repo_root=repo_root)

    conflicts = _value_conflicts(det)
    assert len(conflicts) == 1
    assert field(conflicts[0], "claim_key") == HEIGHT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    assert field(_claim(det, MATERIAL), "current_value") == "plastic"
    material_values = [field(v, "value") for v in field(det, "values") if field(v, "claim_key") == MATERIAL]
    assert sorted(material_values) == ["mostly plastic", "plastic"]

    assert field(_claim(det, COLOURS), "current_value") == "1"

    det2 = discrepancy_detector.detect(ledger, current, now=NOW, judgments=None, repo_root=repo_root)
    conflicts2 = _value_conflicts(det2)
    assert len(conflicts2) == 3
    assert sorted(field(d, "claim_key") for d in conflicts2) == sorted([MATERIAL, COLOURS, HEIGHT])
    assert field(_claim(det2, MATERIAL), "current_value") == "mostly plastic"