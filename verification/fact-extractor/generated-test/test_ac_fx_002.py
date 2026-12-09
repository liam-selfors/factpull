# hotdocs-criterion: sha256:a9d7515602effa7cf26e628d0b5f84d88f2a94bf3822a416845e3b8bf8b2b460
import copy
import dataclasses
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


@dataclasses.dataclass
class _LocalChunk:
    source_id: str
    index: int
    start: int
    end: int
    text: str
    page: object = None


def _find_gen():
    try:
        here = Path(fact_extractor.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _load_records():
    gen = _find_gen()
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
    try:
        return load_module(str(path), "fp_records")
    except Exception:
        return None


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
    assert len(TEXT) == 59
    records = _load_records()
    if records is not None and hasattr(records, "Chunk"):
        return records.Chunk(source_id="s", index=0, start=100, end=159, text=TEXT)
    return _LocalChunk(source_id="s", index=0, start=100, end=159, text=TEXT)


def _check_loc(fact, start, end):
    ev = field(fact, "evidence")
    loc = field(ev, "location")
    assert field(loc, "start") == start
    assert field(loc, "end") == end
    assert field(loc, "page") is None


def test_ac_fx_002_checking_items(tmp_path):
    result = fact_extractor.extract([_chunk()], model="m", call=stub, repo_root=str(tmp_path))
    facts = list(field(result, "facts"))
    assert len(facts) == 2

    f1, f2 = facts
    assert field(f1, "kind") == "entity"
    assert field(f1, "entity_type") == "action_item"
    assert field(f1, "entity_name") == "prepare plan"
    ev1 = field(f1, "evidence")
    assert field(ev1, "source_id") == "s"
    assert field(ev1, "quote") == "Fred owns"
    assert field(ev1, "confidence") == 0.9
    _check_loc(f1, 106, 115)

    assert field(f2, "kind") == "attribute"
    assert field(f2, "attribute") == "due_date"
    assert field(f2, "value") == "June 1"
    assert field(f2, "value_type") == "date"
    ev2 = field(f2, "evidence")
    assert field(ev2, "source_id") == "s"
    assert field(ev2, "quote") == "Deadline is June 1"
    assert field(ev2, "confidence") == 0.8
    _check_loc(f2, 126, 144)

    rejected = list(field(result, "rejected"))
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
        assert field(rej, "item") == item


def test_ac_fx_002_min_confidence_keeps_low_item(tmp_path):
    result = fact_extractor.extract([_chunk()], model="m", call=stub, min_confidence=0.1,
                                    repo_root=str(tmp_path))
    facts = list(field(result, "facts"))
    risks = [f for f in facts if field(f, "entity_type") == "risk"]
    assert len(risks) == 1
    risk = risks[0]
    assert field(risk, "entity_name") == "y"
    ev = field(risk, "evidence")
    assert field(ev, "quote") == "plan"
    assert field(ev, "confidence") == 0.2
    _check_loc(risk, 120, 124)

    reasons = [field(r, "reason") for r in field(result, "rejected")]
    assert "low_confidence" not in reasons