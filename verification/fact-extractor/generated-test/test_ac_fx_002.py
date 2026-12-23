# hotdocs-criterion: sha256:0f2957f0a478a6782f098e6fa4fcb4f779d57b17778a1ca99095c0459df61298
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


def _fp_records():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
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
    {"kind": "attribute", "entity_type": "action_item", "quote": "Fred", "confidence": 0.9},
    {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan",
     "quote": "Fred owns", "confidence": 0.9},
]


def _make_chunk():
    fp = _fp_records()
    assert len(TEXT) == 159 - 100
    return fp.Chunk(source_id="s", index=0, start=100, end=159, text=TEXT)


def _make_stub(calls):
    def stub(system, prompt, schema, *, model, cache_dir=None, **kwargs):
        calls.append({"system": system, "prompt": prompt, "model": model})
        return {"facts": copy.deepcopy(ITEMS)}
    return stub


def _check_location(fact, start, end):
    ev = field(fact, "evidence")
    loc = field(ev, "location")
    assert field(loc, "start") == start
    assert field(loc, "end") == end
    assert field(loc, "page") is None
    assert field(ev, "source_id") == "s"


def test_ac_fx_002_checks_keeps_and_rejects_items(tmp_path):
    chunk = _make_chunk()
    calls = []
    result = fact_extractor.extract([chunk], model="m", call=_make_stub(calls),
                                    repo_root=str(tmp_path))
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    assert len(facts) == 2

    f1, f2 = facts
    assert field(f1, "kind") == "entity"
    assert field(f1, "entity_type") == "action_item"
    assert field(f1, "entity_name") == "prepare plan"
    _check_location(f1, 106, 115)
    ev1 = field(f1, "evidence")
    assert field(ev1, "quote") == "Fred owns"
    assert field(ev1, "confidence") == 0.9

    assert field(f2, "kind") == "attribute"
    assert field(f2, "attribute") == "due_date"
    assert field(f2, "value") == "June 1"
    _check_location(f2, 126, 144)
    ev2 = field(f2, "evidence")
    assert field(ev2, "quote") == "Deadline is June 1"
    assert field(ev2, "confidence") == 0.8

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


def test_ac_fx_002_lower_min_confidence_keeps_item_4(tmp_path):
    chunk = _make_chunk()
    calls = []
    result = fact_extractor.extract([chunk], model="m", call=_make_stub(calls),
                                    min_confidence=0.1, repo_root=str(tmp_path))
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    risks = [f for f in facts
             if field(f, "entity_type") == "risk" and field(f, "entity_name") == "y"]
    assert len(risks) == 1
    risk = risks[0]
    _check_location(risk, 120, 124)
    ev = field(risk, "evidence")
    assert field(ev, "quote") == "plan"
    assert field(ev, "confidence") == 0.2

    reasons = [field(r, "reason") for r in field(result, "rejected")]
    assert "low_confidence" not in reasons