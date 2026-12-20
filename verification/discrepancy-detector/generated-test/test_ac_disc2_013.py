# hotdocs-criterion: sha256:ee2894126e7e46bbef178a6ba55f74f7baaf19cfe1cbcc1dfac83bc7cbc637b7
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


def tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def load_fact_ledger():
    root = tool_root()
    base = root / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


MATERIAL = "attribute|decision|case|material"
COLOURS = "attribute|decision|case|colours"
HEIGHT = "attribute|decision|case|height"
STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def make_fact(source_id, attribute, value):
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
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def build_ledger(fl):
    runs = []
    run_ids = {}
    for source_id, content_hash, digest in (("a", "ha", "da"), ("b", "hb", "db")):
        rid = fl.run_id(source_id, content_hash, "m", "p", 1, digest)
        run_ids[source_id] = rid
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": digest,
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
        fact = make_fact(source_id, attribute, value)
        rid = run_ids[source_id]
        observations.append({
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def claim_by_key(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def value_conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_claim_keys_are_as_expected():
    fl = load_fact_ledger()
    assert fl.claim_key(make_fact("a", "material", "x")) == MATERIAL
    assert fl.claim_key(make_fact("a", "colours", "x")) == COLOURS
    assert fl.claim_key(make_fact("a", "height", "x")) == HEIGHT


def test_judgments_decide_conflicts_and_current_values():
    fl = load_fact_ledger()
    ledger = build_ledger(fl)
    judgments = {
        MATERIAL: {"verdict": "same", "value": "Plastic"},
        COLOURS: {"verdict": "different", "value": None},
        HEIGHT: {"verdict": "conflict", "value": None},
    }
    detection = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now=NOW, judgments=judgments,
        repo_root=str(tool_root()),
    )

    conflicts = value_conflicts(detection)
    assert len(conflicts) == 1
    assert field(conflicts[0], "claim_key") == HEIGHT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    material = claim_by_key(detection, MATERIAL)
    assert field(material, "current_value") == "plastic"
    material_values = sorted(
        field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == MATERIAL
    )
    assert material_values == ["mostly plastic", "plastic"]

    colours = claim_by_key(detection, COLOURS)
    assert field(colours, "current_value") == "1"


def test_without_judgments_all_three_conflict():
    fl = load_fact_ledger()
    ledger = build_ledger(fl)
    detection = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now=NOW, judgments=None,
        repo_root=str(tool_root()),
    )

    conflicts = value_conflicts(detection)
    assert len(conflicts) == 3
    assert sorted(field(d, "claim_key") for d in conflicts) == sorted([MATERIAL, COLOURS, HEIGHT])

    material = claim_by_key(detection, MATERIAL)
    assert field(material, "current_value") == "mostly plastic"