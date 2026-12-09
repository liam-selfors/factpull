# hotdocs-criterion: sha256:09312938f3c73145ddca2a01b059b698b8e5df2535ad5bd85cc62a2d309e4bfa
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
    existing = sys.modules.get("fp_records")
    if existing is not None and hasattr(existing, "fact_from_dict"):
        return existing
    candidates = []
    local = Path(".").resolve() / "gen" / "fp-records"
    candidates.append(local)
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    candidates.append(gen / "fp-records")
    for base in candidates:
        flat = base / "fp_records.py"
        pkg = base / "fp_records" / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), "fp_records")
        if pkg.is_file():
            return load_module(str(pkg), "fp_records")
    raise AssertionError("fp-records module not found")


def _decision_like(fpr, kind_type, name, start, quote):
    return fpr.fact_from_dict({
        "kind": "entity",
        "entity_type": kind_type,
        "entity_name": name,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": start + len(quote), "page": None},
            "quote": quote,
            "confidence": 1.0,
        },
    })


def test_ac_fx_005_link_supersedes():
    fpr = _fp_records()

    d1 = _decision_like(fpr, "decision", "Include LCD", 10, "we add an LCD")
    a1 = _decision_like(fpr, "action_item", "x", 20, "x")
    d2 = _decision_like(fpr, "decision", "advanced chip", 30, "advanced chip")
    d3 = _decision_like(fpr, "decision", "include lcd", 40, "include lcd")
    d4 = _decision_like(fpr, "decision", "Remove LCD", 50, "the LCD goes")

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
             runner=None, environ=None):
        calls.append(((system, prompt, schema), {"model": model, "cache_dir": cache_dir}))
        return {"links": [
            {"newer": 3, "older": 1, "confidence": 0.9},
            {"newer": 1, "older": 3, "confidence": 0.9},
            {"newer": 3, "older": 2, "confidence": 0.3},
            {"newer": 3, "older": 9, "confidence": 0.9},
            {"newer": 3, "older": 1, "confidence": 0.8},
        ]}

    result = fact_extractor.link_supersedes([d1, a1, d2, d3, d4], model="m", call=stub)

    assert len(calls) == 1
    args, kwargs = calls[0]
    expected_list = (
        '1. Include LCD | "we add an LCD"\n'
        '2. advanced chip | "advanced chip"\n'
        '3. Remove LCD | "the LCD goes"'
    )
    assert args[0] == fact_extractor.LINK_PROMPT
    assert args[1] == expected_list
    assert args[2] == fact_extractor.LINK_SCHEMA
    assert kwargs == {"model": "m", "cache_dir": None}

    result = list(result)
    assert len(result) == 1
    f = result[0]
    assert field(f, "kind") == "relationship"
    assert field(f, "entity_type") == "decision"
    assert field(f, "entity_name") == "Remove LCD"
    assert field(f, "relation") == "supersedes"
    assert field(f, "target_type") == "decision"
    assert field(f, "target_name") == "Include LCD"

    ev = field(f, "evidence")
    assert field(ev, "source_id") == "s"
    assert field(ev, "quote") == "the LCD goes"
    assert field(ev, "confidence") == 0.9
    loc = field(ev, "location")
    assert field(loc, "start") == 50
    assert field(loc, "end") == 50 + len("the LCD goes")
    assert field(loc, "page") is None
    assert field(loc, "row") is None
    assert field(loc, "column") is None
    assert field(loc, "pointer") is None

    second = fact_extractor.link_supersedes([d1, a1], model="m", call=stub)
    assert list(second) == []
    assert len(calls) == 1

    assert fact_extractor.LINK_PROMPT.startswith(
        "The numbered lines are decisions from one source"
    )