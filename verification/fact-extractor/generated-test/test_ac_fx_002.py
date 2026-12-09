# hotdocs-criterion: sha256:1ad05fc31a2307428d5bb52b70aa6aa76e4c6ae87cb85e3f77414e358280527a
import copy
import dataclasses
import importlib.util
import os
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


def _gen_dir():
    try:
        here = Path(fact_extractor.__file__).resolve()
    except Exception:
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                return p
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        return cwd_gen
    return None


def _repo_root_kwargs():
    gen = _gen_dir()
    if gen is None:
        return {}
    return {"repo_root": str(gen.parent)}


def _fp_records():
    gen = _gen_dir()
    if gen is None:
        return None
    base = gen / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    return load_module(str(path), "fp_records")


@dataclasses.dataclass
class _FallbackChunk:
    source_id: str
    index: int
    start: int
    end: int
    text: str
    page: object = None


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


def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
    return {"facts": copy.deepcopy(ITEMS)}


def _chunk():
    assert len(TEXT) == 59
    d = {"source_id": "s", "index": 0, "start": 100, "end": 159, "text": TEXT, "page": None}
    fpr = _fp_records()
    if fpr is not None:
        return fpr.chunk_from_dict(d)
    return _FallbackChunk(**d)


def _check_rejection(rej, reason, item):
    assert field(rej, "source_id") == "s"
    assert field(rej, "chunk_index") == 0
    assert field(rej, "reason") == reason
    assert field(rej, "item") == item


def _loc(fact):
    return field(field(fact, "evidence"), "location")


def test_ac_fx_002_checks_keeps_and_rejects_items():
    result = fact_extractor.extract([_chunk()], model="m", call=stub, **_repo_root_kwargs())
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
    assert field(f2, "entity_name") == "prepare plan"
    assert field(f2, "attribute") == "due_date"
    assert field(f2, "value") == "June 1"
    loc2 = _loc(f2)
    assert field(loc2, "start") == 126
    assert field(loc2, "end") == 144

    assert len(rejected) == 4
    _check_rejection(rejected[0], "span_not_found", ITEMS[2])
    _check_rejection(rejected[1], "low_confidence", ITEMS[3])
    _check_rejection(rejected[2], "invalid_fact", ITEMS[4])
    _check_rejection(rejected[3], "duplicate", ITEMS[5])

    Rejection = getattr(fact_extractor, "Rejection", None)
    if Rejection is not None:
        assert rejected == [
            Rejection("s", 0, "span_not_found", ITEMS[2]),
            Rejection("s", 0, "low_confidence", ITEMS[3]),
            Rejection("s", 0, "invalid_fact", ITEMS[4]),
            Rejection("s", 0, "duplicate", ITEMS[5]),
        ]


def test_ac_fx_002_lower_min_confidence_keeps_item_4():
    result = fact_extractor.extract(
        [_chunk()], model="m", call=stub, min_confidence=0.1, **_repo_root_kwargs()
    )
    facts = list(field(result, "facts"))
    risks = [f for f in facts if field(f, "entity_type") == "risk" and field(f, "entity_name") == "y"]
    assert len(risks) == 1
    loc = _loc(risks[0])
    assert field(loc, "start") == 120
    assert field(loc, "end") == 124
    assert field(field(risks[0], "evidence"), "quote") == "plan"

    reasons = [field(r, "reason") for r in field(result, "rejected")]
    assert "low_confidence" not in reasons