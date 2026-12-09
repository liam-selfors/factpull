# hotdocs-criterion: sha256:d6ad30e8e73fb7dfc0cff15a8a951096e0931271484c2431f66b87c9c26d0f42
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


def _fp_records(tool_root):
    base = tool_root / "gen" / "fp-records"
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


def _make(fp, entity_type, name, start, quote, confidence=0.95):
    return fp.fact_from_dict({
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": start + len(quote)},
            "quote": quote,
            "confidence": confidence,
        },
    })


def test_ac_fx_005_link_supersedes():
    tool_root = _tool_root()
    repo_root = str(tool_root)
    fp = _fp_records(tool_root)

    d1 = _make(fp, "decision", "Include LCD", 10, "we add an LCD")
    a1 = _make(fp, "action_item", "x", 20, "do x")
    d2 = _make(fp, "decision", "advanced chip", 30, "advanced chip")
    d3 = _make(fp, "decision", "include lcd", 40, "include lcd")
    d4 = _make(fp, "decision", "Remove LCD", 50, "the LCD goes")

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
        calls.append({"args": (system, prompt, schema), "model": model, "cache_dir": cache_dir})
        return {"links": [
            {"newer": 3, "older": 1, "confidence": 0.9},
            {"newer": 1, "older": 3, "confidence": 0.9},
            {"newer": 3, "older": 2, "confidence": 0.3},
            {"newer": 3, "older": 9, "confidence": 0.9},
            {"newer": 3, "older": 1, "confidence": 0.8},
        ]}

    result = fact_extractor.link_supersedes(
        [d1, a1, d2, d3, d4], model="m", call=stub, repo_root=repo_root
    )

    assert len(calls) == 1
    expected_list = (
        '1. Include LCD | "we add an LCD"\n'
        '2. advanced chip | "advanced chip"\n'
        '3. Remove LCD | "the LCD goes"'
    )
    assert calls[0]["args"] == (fact_extractor.LINK_PROMPT, expected_list, fact_extractor.LINK_SCHEMA)
    assert calls[0]["model"] == "m"
    assert calls[0]["cache_dir"] is None

    assert len(result) == 1
    f = result[0]
    assert field(f, "kind") == "relationship"
    assert field(f, "entity_type") == "decision"
    assert field(f, "entity_name") == "Remove LCD"
    assert field(f, "relation") == "supersedes"
    assert field(f, "target_type") == "decision"
    assert field(f, "target_name") == "Include LCD"

    ev = field(f, "evidence")
    d4_ev = field(d4, "evidence")
    assert field(ev, "source_id") == field(d4_ev, "source_id") == "s"
    assert field(ev, "quote") == field(d4_ev, "quote") == "the LCD goes"
    assert field(ev, "confidence") == 0.9
    loc = field(ev, "location")
    d4_loc = field(d4_ev, "location")
    for name in ("row", "column", "pointer", "start", "end", "page"):
        assert field(loc, name) == field(d4_loc, name), name
    assert field(loc, "start") == 50
    assert field(loc, "end") == 50 + len("the LCD goes")

    # d4's own evidence keeps its confidence.
    assert field(d4_ev, "confidence") == 0.95

    result2 = fact_extractor.link_supersedes([d1, a1], model="m", call=stub, repo_root=repo_root)
    assert list(result2) == []
    assert len(calls) == 1

    assert fact_extractor.LINK_PROMPT.startswith("The numbered lines are decisions from one source")