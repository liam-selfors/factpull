# hotdocs-criterion: sha256:45b5477b0b4dde71d9464d73fa7180f76ba5e5a7f7d1802fe162c95a248eca42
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


def _tool_root():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fp_records(root):
    base = root / "gen" / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_004_duplicate_casefold_and_system_prompt():
    root = _tool_root()
    fp_records = _fp_records(root)

    chunks = [
        fp_records.chunk_from_dict(
            {"source_id": "s", "index": 0, "start": 0, "end": 14, "text": "Fred owns it. "}
        ),
        fp_records.chunk_from_dict(
            {"source_id": "s", "index": 1, "start": 14, "end": 28, "text": "fred owns it. "}
        ),
    ]

    def make_item(i):
        if i == 0:
            name, quote = "Prepare Plan", "Fred owns it."
        else:
            name, quote = "prepare plan", "fred owns it."
        return {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": name,
            "quote": quote,
            "confidence": 0.9,
        }

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
        calls.append(prompt)
        if prompt.endswith("Fred owns it. "):
            return {"facts": [make_item(0)]}
        if prompt.endswith("fred owns it. "):
            return {"facts": [make_item(1)]}
        raise AssertionError("unexpected prompt: " + repr(prompt))

    result = fact_extractor.extract(chunks, model="m", call=stub, repo_root=str(root))

    assert len(calls) == 2

    facts = field(result, "facts")
    rejected = field(result, "rejected")

    assert len(facts) == 1
    fact = facts[0]
    assert field(fact, "entity_name") == "Prepare Plan"
    evidence = field(fact, "evidence")
    location = field(evidence, "location")
    assert field(location, "start") == 0
    assert field(location, "end") == 13

    assert len(rejected) == 1
    rej = rejected[0]
    assert field(rej, "source_id") == "s"
    assert field(rej, "chunk_index") == 1
    assert field(rej, "reason") == "duplicate"
    assert field(rej, "item") == make_item(1)
    assert rej == fact_extractor.Rejection("s", 1, "duplicate", make_item(1))

    prompt = fact_extractor.SYSTEM_PROMPT
    for relation in ("owned_by", "raised_by", "decided_by", "involves", "works_for", "supersedes"):
        assert relation in prompt
    assert prompt.startswith("You extract facts from text for a business database.")