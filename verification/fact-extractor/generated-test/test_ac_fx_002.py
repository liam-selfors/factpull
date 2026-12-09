# hotdocs-criterion: sha256:ae5ead6fd2d03b3930b0fe0ea11e6e956fc72a0d1933066cd499ae2a692f9c89
import copy
import importlib.util
import sys
from pathlib import Path

import fact_extractor


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fp_records():
    base = _tool_root() / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


TEXT = "Remi: Fred owns the plan. Deadline is June 1. Fred owns it."

ITEM1 = {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan",
         "quote": "Fred owns", "confidence": 0.9}
ITEM2 = {"kind": "attribute", "entity_type": "action_item", "entity_name": "prepare plan",
         "attribute": "due_date", "value": "June 1", "value_type": "date",
         "quote": "Deadline is June 1", "confidence": 0.8}
ITEM3 = {"kind": "entity", "entity_type": "decision", "entity_name": "x",
         "quote": "never said", "confidence": 0.9}
ITEM4 = {"kind": "entity", "entity_type": "risk", "entity_name": "y",
         "quote": "plan", "confidence": 0.2}
ITEM5 = {"kind": "attribute", "entity_type": "action_item", "quote": "Fred", "confidence": 0.9}
ITEM6 = {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan",
         "quote": "Fred owns", "confidence": 0.9}

ITEMS = [ITEM1, ITEM2, ITEM3, ITEM4, ITEM5, ITEM6]


def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
    return {"facts": copy.deepcopy(ITEMS)}


def _chunk():
    fp = _fp_records()
    assert len(TEXT) == 159 - 100
    return fp.chunk_from_dict({"source_id": "s", "index": 0, "start": 100, "end": 159,
                               "text": TEXT, "page": None})


def test_ac_fx_002_checks_keeps_and_rejects_items():
    root = str(_tool_root())
    chunk = _chunk()

    result = fact_extractor.extract([chunk], model="m", call=stub, repo_root=root)
    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    assert len(facts) == 2

    f1 = facts[0]
    assert field(f1, "kind") == "entity"
    assert field(f1, "entity_type") == "action_item"
    assert field(f1, "entity_name") == "prepare plan"
    ev1 = field(f1, "evidence")
    assert field(ev1, "source_id") == "s"
    loc1 = field(ev1, "location")
    assert field(loc1, "start") == 106
    assert field(loc1, "end") == 115
    assert field(loc1, "page") is None
    assert field(ev1, "quote") == "Fred owns"
    assert field(ev1, "confidence") == 0.9

    f2 = facts[1]
    assert field(f2, "kind") == "attribute"
    assert field(f2, "entity_type") == "action_item"
    assert field(f2, "entity_name") == "prepare plan"
    assert field(f2, "attribute") == "due_date"
    assert field(f2, "value") == "June 1"
    ev2 = field(f2, "evidence")
    loc2 = field(ev2, "location")
    assert field(loc2, "start") == 126
    assert field(loc2, "end") == 144
    assert field(ev2, "quote") == "Deadline is June 1"
    assert field(ev2, "confidence") == 0.8

    expected = [
        ("span_not_found", ITEM3),
        ("low_confidence", ITEM4),
        ("invalid_fact", ITEM5),
        ("duplicate", ITEM6),
    ]
    assert len(rejected) == len(expected)
    for rej, (reason, item) in zip(rejected, expected):
        assert field(rej, "source_id") == "s"
        assert field(rej, "chunk_index") == 0
        assert field(rej, "reason") == reason
        assert dict(field(rej, "item")) == item


def test_ac_fx_002_lower_min_confidence_keeps_item_4():
    root = str(_tool_root())
    chunk = _chunk()

    result = fact_extractor.extract([chunk], model="m", call=stub, min_confidence=0.1,
                                    repo_root=root)
    facts = list(field(result, "facts"))

    risks = [f for f in facts if field(f, "entity_type") == "risk"]
    assert len(risks) == 1
    risk = risks[0]
    assert field(risk, "entity_name") == "y"
    ev = field(risk, "evidence")
    loc = field(ev, "location")
    assert field(loc, "start") == 120
    assert field(loc, "end") == 124
    assert field(ev, "quote") == "plan"

    reasons = [field(r, "reason") for r in field(result, "rejected")]
    assert "low_confidence" not in reasons