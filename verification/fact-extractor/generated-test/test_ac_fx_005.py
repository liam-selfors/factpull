# hotdocs-criterion: sha256:ef86d3dff4b538c292874a6c134661c6978225bbb82e27cf6fdb8931c4dcf14e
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


def _load_fp_records():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


def _fact(fp, name, entity_type, start, quote):
    return fp.fact_from_dict({
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": start + len(quote), "page": None},
            "quote": quote,
            "confidence": 0.7,
        },
    })


def test_ac_fx_005_link_supersedes(tmp_path):
    fp = _load_fp_records()
    d1 = _fact(fp, "Include LCD", "decision", 10, "we add an LCD")
    a1 = _fact(fp, "x", "action_item", 20, "x")
    d2 = _fact(fp, "advanced chip", "decision", 30, "advanced chip")
    d3 = _fact(fp, "include lcd", "decision", 40, "include lcd")
    d4 = _fact(fp, "Remove LCD", "decision", 50, "the LCD goes")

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

    repo_root = str(tmp_path)
    result = fact_extractor.link_supersedes(
        [d1, a1, d2, d3, d4], model="m", call=stub, repo_root=repo_root)

    assert len(calls) == 1
    args, kwargs = calls[0]
    expected_list = ('1. Include LCD | "we add an LCD"\n'
                     '2. advanced chip | "advanced chip"\n'
                     '3. Remove LCD | "the LCD goes"')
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
    d4_ev = field(d4, "evidence")
    assert field(ev, "source_id") == "s"
    assert field(ev, "quote") == field(d4_ev, "quote") == "the LCD goes"
    assert field(ev, "confidence") == 0.9
    loc = field(ev, "location")
    d4_loc = field(d4_ev, "location")
    for name in ("row", "column", "pointer", "start", "end", "page"):
        assert field(loc, name) == field(d4_loc, name)
    assert field(loc, "start") == 50
    assert field(loc, "end") == 50 + len("the LCD goes")

    result2 = fact_extractor.link_supersedes([d1, a1], model="m", call=stub, repo_root=repo_root)
    assert list(result2) == []
    assert len(calls) == 1

    assert fact_extractor.LINK_PROMPT.startswith(
        "The numbered lines are decisions from one source")