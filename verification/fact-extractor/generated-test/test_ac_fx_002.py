# hotdocs-criterion: sha256:34849902d7d0381be63872d1c9dba9ab36da8700ec3d51388df1757d4f23f671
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
    return next(
        p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen"
    ).parent


def _fp_records():
    base = _tool_root() / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


TEXT = "Remi: Fred owns the plan. Deadline is June 1. Fred owns it."

ITEMS = [
    {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan",
     "quote": "Fred owns", "confidence": 0.9},
    {"kind": "attribute", "entity_type": "action_item", "entity_name": "prepare plan",
     "attribute": "due_date", "value": "June 1", "value_type": "date",
     "quote": "Deadline is June 1", "confidence": 0.8},
    {"kind": "entity", "entity_type": "decision", "entity_name": "x",
     "quote": "never said", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "y",
     "quote": "plan", "confidence": 0.2},
    {"kind": "attribute", "entity_type": "action_item", "entity_name": "z",
     "value_type": "color", "quote": "Fred", "confidence": 0.9},
    {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan",
     "quote": "Fred owns", "confidence": 0.9},
]


def stub(system, prompt, schema, *, model, cache_dir=None):
    return {"facts": copy.deepcopy(ITEMS)}


def _chunk():
    rec = _fp_records()
    return rec.Chunk(source_id="s", index=0, start=100, end=159, text=TEXT, page=None)


def _check_fact(fact, start, end, quote, confidence):
    ev = field(fact, "evidence")
    assert field(ev, "source_id") == "s"
    loc = field(ev, "location")
    assert field(loc, "start") == start
    assert field(loc, "end") == end
    assert field(loc, "page") is None
    assert field(ev, "quote") == quote
    assert abs(field(ev, "confidence") - confidence) < 1e-9


def test_ac_fx_002_check_keep_reject():
    assert len(TEXT) == 59
    chunk = _chunk()
    result = fact_extractor.extract(
        [chunk], model="m", call=stub, repo_root=str(_tool_root())
    )

    facts = list(field(result, "facts"))
    assert len(facts) == 2

    f1, f2 = facts
    assert field(f1, "kind") == "entity"
    assert field(f1, "entity_type") == "action_item"
    assert field(f1, "entity_name") == "prepare plan"
    _check_fact(f1, 106, 115, "Fred owns", 0.9)

    assert field(f2, "kind") == "attribute"
    assert field(f2, "attribute") == "due_date"
    assert field(f2, "value") == "June 1"
    _check_fact(f2, 126, 144, "Deadline is June 1", 0.8)

    rejected = list(field(result, "rejected"))
    expected = [
        ("span_not_found", ITEMS[2]),
        ("low_confidence", ITEMS[3]),
        ("invalid_fact", ITEMS[4]),
        ("duplicate", ITEMS[5]),
    ]
    assert len(rejected) == len(expected)
    for rej, (reason, item) in zip(rejected, expected):
        assert field(rej, "source_id") == "s"
        assert field(rej, "chunk_index") == 0
        assert field(rej, "reason") == reason
        assert field(rej, "item") == item


def test_ac_fx_002_low_min_confidence_keeps_item_4():
    chunk = _chunk()
    result = fact_extractor.extract(
        [chunk], model="m", call=stub, min_confidence=0.1,
        repo_root=str(_tool_root()),
    )
    facts = list(field(result, "facts"))
    risk = [
        f for f in facts
        if field(f, "entity_type") == "risk" and field(f, "entity_name") == "y"
    ]
    assert len(risk) == 1
    _check_fact(risk[0], 120, 124, "plan", 0.2)

    reasons = [field(r, "reason") for r in field(result, "rejected")]
    assert "low_confidence" not in reasons