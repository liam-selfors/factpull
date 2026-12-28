# hotdocs-criterion: sha256:1de1e812872ff52799edc70422c799e47df229875af3b775aa95b81e532da229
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


def _fact_ledger():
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


def _build(fl):
    runs = []
    run_ids = {}
    for source_id, content_hash in (("a", "ha"), ("b", "hb")):
        rid = fl.run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
        run_ids[source_id] = rid
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "digest-" + source_id,
            "started_at": STARTED,
        })

    specs = [
        ("a", "material", "mostly plastic"),
        ("b", "material", "plastic"),
        ("a", "colours", "1"),
        ("b", "colours", "yellow"),
        ("a", "height", "10 cm"),
        ("b", "height", "2.5 cm"),
    ]
    observations = []
    for source_id, attribute, value in specs:
        fact = {
            "kind": "attribute",
            "entity_type": "decision",
            "entity_name": "Case",
            "attribute": attribute,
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
        rid = run_ids[source_id]
        observations.append({
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, key
    return matches[0]


def _value_conflicts(detection):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == "value_conflict"
    ]


def test_ac_disc2_013_judgments_and_canonical_standing_values():
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)
    ledger = _build(fl)
    current = {"a": "ha", "b": "hb"}

    assert fl.claim_key({"kind": "attribute", "entity_type": "decision",
                         "entity_name": "Case", "attribute": "material"}) == MATERIAL

    judgments = {
        MATERIAL: {"verdict": "same", "value": "Plastic"},
        COLOURS: {"verdict": "different", "value": None},
        HEIGHT: {"verdict": "conflict", "value": None},
    }
    detection = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=judgments, repo_root=repo_root
    )

    conflicts = _value_conflicts(detection)
    assert len(conflicts) == 1
    assert field(conflicts[0], "claim_key") == HEIGHT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    assert field(_claim(detection, MATERIAL), "current_value") == "plastic"
    material_values = sorted(
        field(v, "value") for v in field(detection, "values")
        if field(v, "claim_key") == MATERIAL
    )
    assert material_values == ["mostly plastic", "plastic"]

    assert field(_claim(detection, COLOURS), "current_value") == "1"

    detection2 = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=None, repo_root=repo_root
    )
    conflicts2 = _value_conflicts(detection2)
    assert len(conflicts2) == 3
    assert sorted(field(d, "claim_key") for d in conflicts2) == sorted(
        [MATERIAL, COLOURS, HEIGHT]
    )
    assert field(_claim(detection2, MATERIAL), "current_value") == "mostly plastic"