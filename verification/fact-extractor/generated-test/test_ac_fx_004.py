# hotdocs-criterion: sha256:d7f728482401ccb84aae1db5be233a92a453cdba22bbd85330dc7a3c35ccfd9e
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


def _load_fp_records(repo_root):
    base = Path(repo_root) / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _item_for(text):
    stripped = text.strip()
    name = "Prepare Plan" if stripped == "Fred owns it." else "prepare plan"
    return {
        "kind": "entity",
        "entity_type": "action_item",
        "entity_name": name,
        "quote": stripped,
        "confidence": 0.9,
    }


def test_ac_fx_004_case_insensitive_duplicate_rejected_and_prompt_relations():
    repo_root = str(_tool_root())
    fp_records = _load_fp_records(repo_root)

    chunks = [
        fp_records.Chunk(source_id="s", index=0, start=0, end=14, text="Fred owns it. "),
        fp_records.Chunk(source_id="s", index=1, start=14, end=28, text="fred owns it. "),
    ]

    texts = ["Fred owns it. ", "fred owns it. "]
    expected_items = [_item_for(t) for t in texts]
    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None):
        calls.append(prompt)
        for t in texts:
            if prompt.endswith(t) or prompt.endswith(t.strip()):
                return {"facts": [_item_for(t)]}
        raise AssertionError("unexpected prompt: " + repr(prompt))

    result = fact_extractor.extract(chunks, model="m", call=stub, repo_root=repo_root)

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
    assert field(rej, "item") == copy.deepcopy(expected_items[1])

    for name in ("owned_by", "raised_by", "decided_by", "involves", "works_for"):
        assert name in fact_extractor.SYSTEM_PROMPT