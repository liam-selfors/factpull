# hotdocs-criterion: sha256:0320165f11204760528c0217ba26f150635120ba12e07a4f78f19bd5351b4abb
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
    gen = next(
        p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_001_model_call_per_non_blank_chunk(tmp_path):
    fp_records = _tool_fp_records()
    Chunk = fp_records.Chunk

    chunks = [
        Chunk(source_id="sources/q1.mbox", index=0, start=0, end=20,
              text="Ada: we ship Friday.", page=None),
        Chunk(source_id="sources/q1.mbox", index=1, start=20, end=23,
              text=" \n ", page=None),
    ]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"facts": []}

    # repo_root has no gen/ directory, so dependencies come from the tool root,
    # the same fp_records file loaded above.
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

    assert list(field(result, "facts")) == []
    assert list(field(result, "rejected")) == []
    if hasattr(fact_extractor, "ExtractResult"):
        assert result == fact_extractor.ExtractResult(facts=[], rejected=[])

    assert fact_extractor.SCHEMA["properties"]["facts"]["items"]["required"] == [
        "kind", "entity_type", "entity_name", "quote", "confidence",
    ]

    prompt = fact_extractor.SYSTEM_PROMPT
    assert "action_item" in prompt
    assert "decision" in prompt
    assert "exactly" in prompt