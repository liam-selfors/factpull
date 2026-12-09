# hotdocs-criterion: sha256:17a4f3d46b8684d1124d16db63016fc123bd2a316b65996ff7daedc5821a7244
import copy
import importlib.util
import os
import sys
import types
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


def _repo_root():
    cwd = Path(os.getcwd()).resolve()
    if (cwd / "gen" / "fp-records").is_dir():
        return str(cwd)
    for p in Path(fact_extractor.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return str(cwd)


def _records_path(repo_root):
    base = Path(repo_root) / "gen" / "fp-records"
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat
    pkg = base / "fp_records" / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _fp_records(repo_root):
    path = _records_path(repo_root)
    if path is None:
        return None
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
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


def _make_chunk(repo_root):
    assert len(TEXT) == 59
    fp_records = _fp_records(repo_root)
    if fp_records is not None and hasattr(fp_records, "Chunk"):
        return fp_records.Chunk(source_id="s", index=0, start=100, end=159, text=TEXT, page=None)
    return types.SimpleNamespace(source_id="s", index=0, start=100, end=159, text=TEXT, page=None)


def _stub_factory(calls):
    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
        calls.append({"system": system, "prompt": prompt, "model": model})
        return {"facts": copy.deepcopy(ITEMS)}
    return stub


def _check_evidence(fact, start, end, quote, confidence):
    evidence = field(fact, "evidence")
    assert field(evidence, "source_id") == "s"
    location = field(evidence, "location")
    assert field(location, "start") == start
    assert field(location, "end") == end
    assert field(location, "page") is None
    assert field(evidence, "quote") == quote
    assert field(evidence, "confidence") == confidence


def _check_rejection(rejection, reason, item):
    assert field(rejection, "source_id") == "s"
    assert field(rejection, "chunk_index") == 0
    assert field(rejection, "reason") == reason
    assert field(rejection, "item") == item


def test_ac_fx_002_checks_keeps_and_rejects_items():
    repo_root = _repo_root()
    chunk = _make_chunk(repo_root)
    calls = []
    result = fact_extractor.extract([chunk], model="m", call=_stub_factory(calls),
                                    repo_root=repo_root)
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    assert len(facts) == 2

    first = facts[0]
    assert field(first, "kind") == "entity"
    assert field(first, "entity_type") == "action_item"
    assert field(first, "entity_name") == "prepare plan"
    _check_evidence(first, 106, 115, "Fred owns", 0.9)

    second = facts[1]
    assert field(second, "kind") == "attribute"
    assert field(second, "entity_name") == "prepare plan"
    assert field(second, "attribute") == "due_date"
    assert field(second, "value") == "June 1"
    assert field(second, "value_type") == "date"
    _check_evidence(second, 126, 144, "Deadline is June 1", 0.8)

    rejected = list(field(result, "rejected"))
    assert len(rejected) == 4
    _check_rejection(rejected[0], "span_not_found", ITEMS[2])
    _check_rejection(rejected[1], "low_confidence", ITEMS[3])
    _check_rejection(rejected[2], "invalid_fact", ITEMS[4])
    _check_rejection(rejected[3], "duplicate", ITEMS[5])


def test_ac_fx_002_lower_min_confidence_keeps_item_4():
    repo_root = _repo_root()
    chunk = _make_chunk(repo_root)
    calls = []
    result = fact_extractor.extract([chunk], model="m", call=_stub_factory(calls),
                                    min_confidence=0.1, repo_root=repo_root)
    assert len(calls) == 1

    facts = list(field(result, "facts"))
    kept = [f for f in facts
            if field(f, "entity_type") == "risk" and field(f, "entity_name") == "y"]
    assert len(kept) == 1
    risk = kept[0]
    assert field(risk, "kind") == "entity"
    _check_evidence(risk, 120, 124, "plan", 0.2)

    assert len(facts) == 3
    assert facts[2] is risk or facts[2] == risk

    reasons = [field(r, "reason") for r in field(result, "rejected")]
    assert "low_confidence" not in reasons