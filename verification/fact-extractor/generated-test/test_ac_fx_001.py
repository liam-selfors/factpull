# hotdocs-criterion: sha256:99bcc6b450d73f656cdc33b54b5886c5a0327d155a0aa2e83795ab5e0445c86c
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


def _tool_gen_dir():
    return next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")


def _load_fp_records():
    base = _tool_gen_dir() / "fp-records"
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


def test_extract_calls_model_once_per_non_blank_chunk(tmp_path, monkeypatch):
    # Run from an empty directory so the default repo_root "." has no gen/
    # and dependencies come from the tool root, the same copy loaded here.
    monkeypatch.chdir(tmp_path)
    fp_records = _load_fp_records()

    chunks = [
        fp_records.Chunk(source_id="sources/q1.mbox", index=0, start=0, end=20,
                         text="Ada: we ship Friday."),
        fp_records.Chunk(source_id="sources/q1.mbox", index=1, start=20, end=23,
                         text=" \n "),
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
    if hasattr(fact_extractor, "ExtractResult"):
        assert result == fact_extractor.ExtractResult(facts=[], rejected=[])

    assert fact_extractor.SCHEMA["properties"]["facts"]["items"]["required"] == [
        "kind", "entity_type", "entity_name", "quote", "confidence"
    ]

    prompt = fact_extractor.SYSTEM_PROMPT
    assert "action_item" in prompt
    assert "decision" in prompt
    assert "copied exactly, character for character" in prompt