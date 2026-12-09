# hotdocs-criterion: sha256:07e85662116244b7e405622c8d10f9b48d0ebaa74eb1893e40b5287974213e2d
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


def _gen_dir():
    return next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")


def _load_fp_records():
    gen = _gen_dir()
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _item_for(prompt):
    if prompt.endswith("Fred owns it. ") or "\n\nFred owns it." in prompt:
        name = "Prepare Plan"
        quote = "Fred owns it."
    else:
        name = "prepare plan"
        quote = "fred owns it."
    return {
        "kind": "entity",
        "entity_type": "action_item",
        "entity_name": name,
        "quote": quote,
        "confidence": 0.9,
    }


def test_ac_fx_004_duplicate_rejected_casefold_and_system_prompt():
    fp_records = _load_fp_records()
    Chunk = fp_records.Chunk

    chunks = [
        Chunk(source_id="s", index=0, start=0, end=14, text="Fred owns it. "),
        Chunk(source_id="s", index=1, start=14, end=28, text="fred owns it. "),
    ]

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
             runner=None, environ=None):
        calls.append(prompt)
        return {"facts": [_item_for(prompt)]}

    repo_root = str(_gen_dir().parent)
    result = fact_extractor.extract(chunks, model="m", call=stub, repo_root=repo_root)

    assert len(calls) == 2

    facts = field(result, "facts")
    rejected = field(result, "rejected")

    assert len(facts) == 1
    fact = facts[0]
    assert field(fact, "kind") == "entity"
    assert field(fact, "entity_type") == "action_item"
    assert field(fact, "entity_name") == "Prepare Plan"
    evidence = field(fact, "evidence")
    location = field(evidence, "location")
    assert field(location, "start") == 0
    assert field(location, "end") == 13
    assert field(evidence, "quote") == "Fred owns it."
    assert field(evidence, "source_id") == "s"

    expected_item = {
        "kind": "entity",
        "entity_type": "action_item",
        "entity_name": "prepare plan",
        "quote": "fred owns it.",
        "confidence": 0.9,
    }
    assert len(rejected) == 1
    rej = rejected[0]
    assert field(rej, "source_id") == "s"
    assert field(rej, "chunk_index") == 1
    assert field(rej, "reason") == "duplicate"
    assert field(rej, "item") == expected_item
    assert rej == fact_extractor.Rejection("s", 1, "duplicate", expected_item)

    prompt = fact_extractor.SYSTEM_PROMPT
    for word in ("owned_by", "raised_by", "decided_by", "involves", "works_for", "supersedes"):
        assert word in prompt
    assert prompt.startswith("You extract facts from text for a business database.")