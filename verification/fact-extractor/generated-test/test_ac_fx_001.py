# hotdocs-criterion: sha256:99af540544797c8484705cdaa3c9dc6b63ae5e9006167e398617d997ea43d2dd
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


def _records_path():
    local = Path(os.getcwd()) / "gen" / "fp-records"
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
        base = gen / "fp-records"
    flat = base / "fp_records.py"
    return flat if flat.is_file() else base / "fp_records" / "__init__.py"


def _fp_records():
    path = _records_path().resolve()
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_001_calls_model_once_per_non_blank_chunk():
    fp_records = _fp_records()
    Chunk = fp_records.Chunk

    chunks = [
        Chunk(source_id="sources/q1.mbox", index=0, start=0, end=20, text="Ada: we ship Friday."),
        Chunk(source_id="sources/q1.mbox", index=1, start=20, end=23, text=" \n "),
    ]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"facts": []}

    result = fact_extractor.extract(chunks, model="claude-sonnet-5-5", call=stub, cache_dir="/tmp/c")

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (
        fact_extractor.SYSTEM_PROMPT,
        "Source: sources/q1.mbox\n\nAda: we ship Friday.",
        fact_extractor.SCHEMA,
    )
    assert kwargs == {"model": "claude-sonnet-5-5", "cache_dir": "/tmp/c"}

    assert list(field(result, "facts")) == []
    assert list(field(result, "rejected")) == []
    if hasattr(fact_extractor, "ExtractResult") and not isinstance(result, dict):
        assert result == fact_extractor.ExtractResult(facts=[], rejected=[])

    assert fact_extractor.SCHEMA["properties"]["facts"]["items"]["required"] == [
        "kind",
        "entity_type",
        "entity_name",
        "quote",
        "confidence",
    ]

    prompt = fact_extractor.SYSTEM_PROMPT
    assert "action_item" in prompt
    assert "decision" in prompt
    assert "copied exactly, character for character" in prompt