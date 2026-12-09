# hotdocs-criterion: sha256:7cb9cbe623a9d74d08c7cfd1148fa7578e4d2738b6c45df2c91cab0186ea4713
import copy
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


def test_ac_fx_004_case_insensitive_duplicate_and_system_prompt():
    root = _tool_root()
    fp_records = _fp_records(root)
    Chunk = fp_records.Chunk

    chunks = [
        Chunk(source_id="s", index=0, start=0, end=14, text="Fred owns it. "),
        Chunk(source_id="s", index=1, start=14, end=28, text="fred owns it. "),
    ]

    names = {"Fred owns it. ": "Prepare Plan", "fred owns it. ": "prepare plan"}
    returned_items = {}
    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None):
        calls.append((system, prompt, schema, model, cache_dir))
        text = None
        for t in names:
            if prompt.endswith("\n\n" + t) or prompt.endswith(t):
                text = t
                break
        assert text is not None, prompt
        item = {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": names[text],
            "quote": text.strip(),
            "confidence": 0.9,
        }
        returned_items[text] = copy.deepcopy(item)
        return {"facts": [item]}

    result = fact_extractor.extract(chunks, model="m", call=stub, repo_root=str(root))

    assert len(calls) == 2

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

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
    assert field(rej, "item") == returned_items["fred owns it. "]

    prompt = fact_extractor.SYSTEM_PROMPT
    for word in ("owned_by", "raised_by", "decided_by", "involves", "works_for", "supersedes"):
        assert word in prompt
    assert prompt.startswith("You extract facts from text for a business database.")