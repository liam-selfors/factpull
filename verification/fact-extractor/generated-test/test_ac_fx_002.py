# hotdocs-criterion: sha256:6d075783b53e4c2ea637c2f2fa9a8e842d27a0954a7c55063f5c1e14726c0377
import copy
import importlib.util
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


def find_gen():
    try:
        here = Path(fact_extractor.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def fp_records_path(repo_root):
    candidates = []
    if repo_root is not None:
        candidates.append(Path(repo_root) / "gen" / "fp-records")
    gen = find_gen()
    if gen is not None:
        candidates.append(gen / "fp-records")
    for base in candidates:
        flat = base / "fp_records.py"
        if flat.is_file():
            return flat
        pkg = base / "fp_records" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def load_fp_records(repo_root):
    path = fp_records_path(repo_root)
    if path is None:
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


def repo_root_for():
    gen = find_gen()
    if gen is not None:
        return str(gen.parent)
    return "."


def make_chunk(repo_root):
    fp_records = load_fp_records(repo_root)
    if fp_records is not None and hasattr(fp_records, "Chunk"):
        return fp_records.Chunk(source_id="s", index=0, start=100, end=159, text=TEXT)
    return types.SimpleNamespace(source_id="s", index=0, start=100, end=159, text=TEXT, page=None)


def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
    return {"facts": copy.deepcopy(ITEMS)}


def location(fact):
    return field(field(fact, "evidence"), "location")


def test_ac_fx_002_check_keep_reject():
    repo_root = repo_root_for()
    chunk = make_chunk(repo_root)
    assert len(TEXT) == 59
    result = fact_extractor.extract([chunk], model="m", call=stub, repo_root=repo_root)

    facts = list(field(result, "facts"))
    assert len(facts) == 2

    f1, f2 = facts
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

    assert field(f2, "kind") == "attribute"
    assert field(f2, "attribute") == "due_date"
    assert field(f2, "value") == "June 1"
    loc2 = location(f2)
    assert field(loc2, "start") == 126
    assert field(loc2, "end") == 144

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


def test_ac_fx_002_min_confidence_keeps_low_item():
    repo_root = repo_root_for()
    chunk = make_chunk(repo_root)
    result = fact_extractor.extract(
        [chunk], model="m", call=stub, min_confidence=0.1, repo_root=repo_root
    )
    facts = list(field(result, "facts"))
    risks = [
        f for f in facts
        if field(f, "entity_type") == "risk" and field(f, "entity_name") == "y"
    ]
    assert len(risks) == 1
    loc = location(risks[0])
    assert field(loc, "start") == 120
    assert field(loc, "end") == 124

    reasons = [field(r, "reason") for r in field(result, "rejected")]
    assert "low_confidence" not in reasons