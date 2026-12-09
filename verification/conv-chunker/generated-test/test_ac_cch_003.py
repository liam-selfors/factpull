# hotdocs-criterion: sha256:992f09190bec6e11bc42eef64b7f332ca9368fc95e7743f89a79cbf5a759b334
import importlib.util
import inspect
import sys
import types
from pathlib import Path

import conv_chunker


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _conversations():
    m1 = types.SimpleNamespace(
        message_id="m1",
        sender="ada@x",
        sent_at="2025-03-01T09:00:00Z",
        location="message 1",
        text="Ship\nFriday?",
    )
    m2 = types.SimpleNamespace(
        message_id="m2",
        sender="bo@x",
        sent_at=None,
        location="message 3",
        text="Yes.",
    )
    m3 = types.SimpleNamespace(
        message_id="m3",
        sender="slack:U1",
        sent_at=None,
        location="g/d.json message 1",
        text="ok",
    )
    ada = types.SimpleNamespace(participant_id="ada@x", display_name="Ada")
    a = types.SimpleNamespace(
        source_id="s",
        conversation_id="c1",
        title="Launch",
        medium="email",
        participants=[ada],
        messages=[m1, m2],
    )
    b = types.SimpleNamespace(
        source_id="s",
        conversation_id="c2",
        title=None,
        medium="chat",
        participants=[],
        messages=[m3],
    )
    return a, b


def test_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    gen = next(
        p for p in Path(conv_chunker.__file__).resolve().parents if p.name == "gen"
    )
    tool_root = gen.parent
    expected_path = (tool_root / "gen" / "fp-records" / "fp_records.py").resolve()
    assert expected_path.is_file()

    fp_records = load_module(str(expected_path), "fp_records")

    a, _b = _conversations()
    result = conv_chunker.chunk_conversations([a], repo_root=str(r))

    text, chunks = result
    chunks = list(chunks)
    assert len(chunks) == 1
    chunk = chunks[0]

    chunk_cls_file = Path(inspect.getfile(type(chunk))).resolve()
    assert chunk_cls_file == expected_path
    assert type(chunk).__name__ == "Chunk"
    assert isinstance(chunk, fp_records.Chunk)

    assert field(chunk, "source_id") == "s"
    assert field(chunk, "index") == 0
    assert field(chunk, "text") == text