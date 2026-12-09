# hotdocs-criterion: sha256:2f8a623ea66a718cfe1acbf90a6c4458d04d8b05af4169141aa95e32ad40b585
"""AC-CCH-003: chunk_conversations falls back to the tool root's fp-records
when repo_root has no gen directory for it."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import conv_chunker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    here = Path(conv_chunker.__file__).resolve()
    gen = next(p for p in here.parents if p.name == "gen")
    return gen.parent


def _fp_records_module(expected_path):
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == expected_path:
            return existing
    return load_module(str(expected_path), "fp_records")


def _conversations():
    a = SimpleNamespace(
        source_id="s",
        conversation_id="c1",
        title="Launch",
        medium="email",
        participants=[SimpleNamespace(participant_id="ada@x", display_name="Ada")],
        messages=[
            SimpleNamespace(
                message_id="m1",
                sender="ada@x",
                sent_at="2025-03-01T09:00:00Z",
                location="message 1",
                text="Ship\nFriday?",
            ),
            SimpleNamespace(
                message_id="m2",
                sender="bo@x",
                sent_at=None,
                location="message 3",
                text="Yes.",
            ),
        ],
    )
    b = SimpleNamespace(
        source_id="s",
        conversation_id="c2",
        title=None,
        medium="chat",
        participants=[],
        messages=[
            SimpleNamespace(
                message_id="m3",
                sender="slack:U1",
                sent_at=None,
                location="g/d.json message 1",
                text="ok",
            ),
        ],
    )
    return a, b


def test_ac_cch_003_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()

    expected_path = (_tool_root() / "gen" / "fp-records" / "fp_records.py").resolve()
    assert expected_path.is_file(), expected_path

    fp_records = _fp_records_module(expected_path)

    a, _b = _conversations()
    result = conv_chunker.chunk_conversations([a], repo_root=str(r))

    text, chunks = result
    assert isinstance(text, str)
    assert len(chunks) == 1

    chunk = chunks[0]
    chunk_cls = type(chunk)
    assert chunk_cls.__name__ == "Chunk"

    defining = sys.modules.get(chunk_cls.__module__)
    assert defining is not None
    assert Path(defining.__file__).resolve() == expected_path

    assert isinstance(chunk, fp_records.Chunk)
    assert field(chunk, "source_id") == "s"
    assert field(chunk, "index") == 0