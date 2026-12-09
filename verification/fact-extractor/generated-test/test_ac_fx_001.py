# hotdocs-criterion: sha256:69c5612435c211b9e8341d35016457bc8ee8df15d10f4831aaa0013359a55e8f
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


def _tool_gen():
    return next(
        p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen"
    )


def _load_fp_records():
    gen = _tool_gen()
    base = gen / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_001_model_call_once_per_non_blank_chunk():
    fp_records = _load_fp_records()
    repo_root = str(_tool_gen().parent)

    chunks = [
        fp_records.Chunk(
            source_id="sources/q1.mbox",
            index=0,
            start=0,
            end=20,
            text="Ada: we ship Friday.",
        ),
        fp_records.Chunk(
            source_id="sources/q1.mbox",
            index=1,
            start=20,
            end=23,
            text=" \n ",
        ),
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
        repo_root=repo_root,
    )

    # The stub was called exactly once, for the non-blank chunk only.
    assert len(calls) == 1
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
    assert result == fact_extractor.ExtractResult(facts=[], rejected=[])

    # Schema item required keys.
    assert fact_extractor.SCHEMA["properties"]["facts"]["items"]["required"] == [
        "kind",
        "entity_type",
        "entity_name",
        "quote",
        "confidence",
    ]

    # System prompt contents.
    assert "action_item" in fact_extractor.SYSTEM_PROMPT
    assert "decision" in fact_extractor.SYSTEM_PROMPT
    assert "copied exactly, character for character" in fact_extractor.SYSTEM_PROMPT