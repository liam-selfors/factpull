# hotdocs-criterion: sha256:7e4c33e66d1fba53b8b926bc0339f9a0c6d65b5c66278a798fa0090fba9a4cfb
"""AC-FX-001: extract calls the model once per non-blank chunk with the
documented system prompt, user prompt, schema, model and cache directory."""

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
    gen = next(
        p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _fp_records(tool_root):
    base = tool_root / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_001_model_call_per_non_blank_chunk():
    tool_root = _tool_root()
    fp_records = _fp_records(tool_root)
    Chunk = fp_records.Chunk

    chunks = [
        Chunk(source_id="sources/q1.mbox", index=0, start=0, end=20,
              text="Ada: we ship Friday."),
        Chunk(source_id="sources/q1.mbox", index=1, start=20, end=23,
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
        repo_root=str(tool_root),
    )

    # The stub was called exactly once (the whitespace-only chunk is not sent).
    assert len(calls) == 1, calls
    args, kwargs = calls[0]
    assert args == (
        fact_extractor.SYSTEM_PROMPT,
        "Source: sources/q1.mbox\n\nAda: we ship Friday.",
        fact_extractor.SCHEMA,
    )
    assert kwargs == {"model": "claude-sonnet-5-5", "cache_dir": "/tmp/c"}

    # It returns ExtractResult(facts=[], rejected=[]).
    assert list(field(result, "facts")) == []
    assert list(field(result, "rejected")) == []
    if not isinstance(result, dict) and hasattr(fact_extractor, "ExtractResult"):
        assert result == fact_extractor.ExtractResult(facts=[], rejected=[])

    # SCHEMA's fact items require exactly these keys, in this order.
    assert fact_extractor.SCHEMA["properties"]["facts"]["items"]["required"] == [
        "kind", "entity_type", "entity_name", "quote", "confidence",
    ]

    # SYSTEM_PROMPT mentions the conversation entity types and exact quoting.
    prompt = fact_extractor.SYSTEM_PROMPT
    assert "action_item" in prompt
    assert "decision" in prompt
    assert "exactly" in prompt