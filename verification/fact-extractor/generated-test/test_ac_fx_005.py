# hotdocs-criterion: sha256:ac0d2cc2bc7e8275b918407403f6e26f8c86401d10cb9a6fdd326e4b919a4556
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


def _make(fp, kind, entity_type, name, start, quote, confidence):
    return fp.fact_from_dict({
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": name,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": start + len(quote), "page": None},
            "quote": quote,
            "confidence": confidence,
        },
    })


def test_ac_fx_005_link_supersedes(monkeypatch):
    fp = _fp_records()
    tool_root = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen").parent
    monkeypatch.chdir(tool_root)

    d1 = _make(fp, "entity", "decision", "Include LCD", 10, "we add an LCD", 0.95)
    a1 = _make(fp, "entity", "action_item", "x", 20, "x", 0.95)
    d2 = _make(fp, "entity", "decision", "advanced chip", 30, "advanced chip", 0.95)
    d3 = _make(fp, "entity", "decision", "include lcd", 40, "include lcd", 0.95)
    d4 = _make(fp, "entity", "decision", "Remove LCD", 50, "the LCD goes", 0.7)

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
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
    expected_list = '1. Include LCD | "we add an LCD"\n2. advanced chip | "advanced chip"\n3. Remove LCD | "the LCD goes"'
    assert args == (fact_extractor.LINK_PROMPT, expected_list, fact_extractor.LINK_SCHEMA)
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
    assert field(f, "attribute") is None
    assert field(f, "value") is None
    assert field(f, "value_type") is None

    ev = field(f, "evidence")
    d4_ev = d4.evidence
    assert field(ev, "source_id") == d4_ev.source_id == "s"
    assert field(ev, "quote") == d4_ev.quote == "the LCD goes"
    assert field(ev, "confidence") == 0.9
    loc = field(ev, "location")
    for name in ("row", "column", "pointer", "start", "end", "page"):
        assert field(loc, name) == getattr(d4_ev.location, name)
    assert field(loc, "start") == 50

    second = fact_extractor.link_supersedes([d1, a1], model="m", call=stub)
    assert list(second) == []
    assert len(calls) == 1

    assert fact_extractor.LINK_PROMPT.startswith("The numbered lines are decisions from one source")