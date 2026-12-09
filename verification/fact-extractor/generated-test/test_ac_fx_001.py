# hotdocs-criterion: sha256:ebf8946157e0fd8eb2ac59f79e8bb6f760c237fbfd0d6cf9ceba369c8cb5303d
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


def _records_module():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_001_model_call_once_per_non_blank_chunk(tmp_path):
    records = _records_module()
    chunks = [
        records.Chunk(source_id="sources/q1.mbox", index=0, start=0, end=20,
                      text="Ada: we ship Friday."),
        records.Chunk(source_id="sources/q1.mbox", index=1, start=20, end=23,
                      text=" \n "),
    ]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"facts": []}

    result = fact_extractor.extract(
        chunks,
        model="claude-sonnet-5-5",
        call=stub,
        cache_dir="/tmp/c",
        repo_root=str(tmp_path),
    )

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (
        fact_extractor.SYSTEM_PROMPT,
        "Source: sources/q1.mbox\n\nAda: we ship Friday.",
        fact_extractor.SCHEMA,
    )
    assert kwargs == {"model": "claude-sonnet-5-5", "cache_dir": "/tmp/c"}

    assert type(result).__name__ == "ExtractResult"
    assert list(field(result, "facts")) == []
    assert list(field(result, "rejected")) == []

    assert fact_extractor.SCHEMA["properties"]["facts"]["items"]["required"] == [
        "kind", "entity_type", "entity_name", "quote", "confidence",
    ]

    prompt = fact_extractor.SYSTEM_PROMPT
    assert "action_item" in prompt
    assert "decision" in prompt
    assert "copied exactly, character for character" in prompt