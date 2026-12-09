# hotdocs-criterion: sha256:95e42ae163ee18943c9e5a1ad7760eeb1e0b57e955791f404eafb85b38e72b79
import copy
import importlib.util
import os
import subprocess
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
    return next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")


def _fp_records(repo_root):
    base = Path(repo_root) / "gen" / "fp-records"
    if not base.is_dir():
        base = _gen_dir() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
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


def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
         runner=subprocess.run, environ=None):
    return {"facts": copy.deepcopy(ITEMS)}


def _make_chunk(repo_root):
    assert len(TEXT) == 59
    fp = _fp_records(repo_root)
    return fp.chunk_from_dict({"source_id": "s", "index": 0, "start": 100, "end": 159,
                               "text": TEXT, "page": None})


def _check_location(fact, start, end):
    ev = field(fact, "evidence")
    loc = field(ev, "location")
    assert field(loc, "start") == start
    assert field(loc, "end") == end
    assert field(loc, "page") is None


def test_ac_fx_002(tmp_path):
    repo_root = str(tmp_path)
    chunk = _make_chunk(repo_root)

    result = fact_extractor.extract([chunk], model="m", call=stub, repo_root=repo_root)

    facts = list(field(result, "facts"))
    assert len(facts) == 2

    f1, f2 = facts
    assert field(f1, "kind") == "entity"
    assert field(f1, "entity_type") == "action_item"
    assert field(f1, "entity_name") == "prepare plan"
    ev1 = field(f1, "evidence")
    assert field(ev1, "source_id") == "s"
    _check_location(f1, 106, 115)
    assert field(ev1, "quote") == "Fred owns"
    assert field(ev1, "confidence") == 0.9

    assert field(f2, "kind") == "attribute"
    assert field(f2, "attribute") == "due_date"
    assert field(f2, "value") == "June 1"
    _check_location(f2, 126, 144)
    assert field(field(f2, "evidence"), "quote") == "Deadline is June 1"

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

    result2 = fact_extractor.extract([chunk], model="m", call=stub,
                                     min_confidence=0.1, repo_root=repo_root)
    facts2 = list(field(result2, "facts"))
    risks = [f for f in facts2
             if field(f, "entity_type") == "risk" and field(f, "entity_name") == "y"]
    assert len(risks) == 1
    _check_location(risks[0], 120, 124)
    assert field(field(risks[0], "evidence"), "quote") == "plan"
    reasons2 = [field(r, "reason") for r in field(result2, "rejected")]
    assert "low_confidence" not in reasons2