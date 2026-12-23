# hotdocs-criterion: sha256:57a53bb3b5bc2e2fd55d346b22a57e5e59e6960da9f4ad681d879f3650b16b3d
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


def _item_for(text):
    name = "Prepare Plan" if text.startswith("Fred") else "prepare plan"
    return {
        "kind": "entity",
        "entity_type": "action_item",
        "entity_name": name,
        "quote": text.strip(),
        "confidence": 0.9,
    }


def test_ac_fx_004_duplicate_rejected_and_system_prompt(tmp_path):
    fp_records = _fp_records()
    chunks = [
        fp_records.Chunk(source_id="s", index=0, start=0, end=14, text="Fred owns it. "),
        fp_records.Chunk(source_id="s", index=1, start=14, end=28, text="fred owns it. "),
    ]
    texts = {fact_extractor.user_prompt(c): c.text for c in chunks}
    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, **kwargs):
        calls.append(prompt)
        text = texts[prompt]
        return {"facts": [_item_for(text)]}

    result = fact_extractor.extract(chunks, model="m", call=stub, repo_root=str(tmp_path))

    assert len(calls) == 2

    facts = field(result, "facts")
    assert len(facts) == 1
    fact = facts[0]
    assert field(fact, "kind") == "entity"
    assert field(fact, "entity_type") == "action_item"
    assert field(fact, "entity_name") == "Prepare Plan"
    evidence = field(fact, "evidence")
    location = field(evidence, "location")
    assert field(location, "start") == 0
    assert field(location, "end") == 13
    assert field(evidence, "source_id") == "s"
    assert field(evidence, "quote") == "Fred owns it."

    rejected = field(result, "rejected")
    assert len(rejected) == 1
    rej = rejected[0]
    assert field(rej, "source_id") == "s"
    assert field(rej, "chunk_index") == 1
    assert field(rej, "reason") == "duplicate"
    assert field(rej, "item") == _item_for("fred owns it. ")

    prompt = fact_extractor.SYSTEM_PROMPT
    for relation in ("owned_by", "raised_by", "decided_by", "involves", "works_for", "supersedes"):
        assert relation in prompt
    assert prompt.startswith("You extract facts from text for a business database.")