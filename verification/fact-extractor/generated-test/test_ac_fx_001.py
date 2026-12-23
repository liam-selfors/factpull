# hotdocs-criterion: sha256:04056eb2b01c6384eff4d9e995cacb1e793930e5ae4f02eed559f4ef9d26e0aa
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


def _tool_fp_records():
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


def test_ac_fx_001_model_call_per_non_blank_chunk(tmp_path, monkeypatch):
    # A fresh working directory with no gen/ so dependencies come from the tool root,
    # the same copy this test loads Chunk from.
    monkeypatch.chdir(tmp_path)
    fp_records = _tool_fp_records()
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
    assert args[0] is fact_extractor.SYSTEM_PROMPT or args[0] == fact_extractor.SYSTEM_PROMPT
    assert kwargs == {"model": "claude-sonnet-5-5", "cache_dir": "/tmp/c"}

    assert list(field(result, "facts")) == []
    assert list(field(result, "rejected")) == []
    assert type(result).__name__ == "ExtractResult"

    assert fact_extractor.SCHEMA["properties"]["facts"]["items"]["required"] == [
        "kind", "entity_type", "entity_name", "quote", "confidence",
    ]

    assert "action_item" in fact_extractor.SYSTEM_PROMPT
    assert "decision" in fact_extractor.SYSTEM_PROMPT
    assert "copied exactly, character for character" in fact_extractor.SYSTEM_PROMPT