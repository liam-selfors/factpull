# hotdocs-criterion: sha256:4d4caa7d1fc03967b8b18ebae5489843c58100db227daa25d50684782c287655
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


def _fp_records():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py" if (base / "fp_records.py").is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


TEXT0 = "Fred owns it. "
TEXT1 = "fred owns it. "

ITEM0 = {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare Plan",
         "quote": TEXT0.strip(), "confidence": 0.9}
ITEM1 = {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan",
         "quote": TEXT1.strip(), "confidence": 0.9}


def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
    if prompt.endswith(TEXT0):
        return {"facts": [dict(ITEM0)]}
    if prompt.endswith(TEXT1):
        return {"facts": [dict(ITEM1)]}
    raise AssertionError("unexpected prompt: " + repr(prompt))


def test_ac_fx_004_duplicate_rejected_casefold(tmp_path):
    fp_records = _fp_records()
    chunks = [
        fp_records.Chunk(source_id="s", index=0, start=0, end=14, text=TEXT0),
        fp_records.Chunk(source_id="s", index=1, start=14, end=28, text=TEXT1),
    ]

    result = fact_extractor.extract(chunks, model="m", call=stub, repo_root=str(tmp_path))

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
    assert field(rej, "item") == ITEM1


def test_ac_fx_004_system_prompt_relations():
    prompt = fact_extractor.SYSTEM_PROMPT
    for relation in ("owned_by", "raised_by", "decided_by", "involves", "works_for", "supersedes"):
        assert relation in prompt
    assert prompt.startswith("You extract facts from text for a business database.")