# hotdocs-criterion: sha256:04498e614b358996d5c6414bd2c47e4d97a9e8909614b309b62d0b7e3882777b
import copy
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


def _load_fp_records():
    root = _tool_root()
    base = root / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_004_casefold_duplicate_rejected_and_prompt_contents():
    fp_records = _load_fp_records()
    Chunk = fp_records.Chunk

    chunks = [
        Chunk(source_id="s", index=0, start=0, end=14, text="Fred owns it. "),
        Chunk(source_id="s", index=1, start=14, end=28, text="fred owns it. "),
    ]

    names = {"Fred owns it. ": "Prepare Plan", "fred owns it. ": "prepare plan"}
    returned_items = {}

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
             runner=None, environ=None):
        text = prompt.split("\n\n", 1)[1] if "\n\n" in prompt else prompt
        name = names[text]
        item = {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": name,
            "quote": text.strip(),
            "confidence": 0.9,
        }
        returned_items[name] = copy.deepcopy(item)
        return {"facts": [item]}

    result = fact_extractor.extract(
        chunks, model="m", call=stub, repo_root=str(_tool_root())
    )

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
    assert field(rej, "item") == returned_items["prepare plan"]
    if not isinstance(rej, dict):
        expected = fact_extractor.Rejection("s", 1, "duplicate", returned_items["prepare plan"])
        assert rej == expected

    prompt = fact_extractor.SYSTEM_PROMPT
    for word in ("owned_by", "raised_by", "decided_by", "involves", "works_for", "supersedes"):
        assert word in prompt
    assert prompt.startswith("You extract facts from text for a business database.")