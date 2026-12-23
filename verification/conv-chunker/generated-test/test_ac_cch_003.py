# hotdocs-criterion: sha256:1b97ab2920a1c6b129569afcbde58d0316fac8ff642e1454063362f058a57d2f
import importlib.util
import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

import conv_chunker


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_fp_records_path():
    gen = next(
        p for p in Path(conv_chunker.__file__).resolve().parents if p.name == "gen"
    )
    tool_root = gen.parent
    return tool_root / "gen" / "fp-records" / "fp_records.py"


def _tool_fp_records_module(path):
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file is not None and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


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


def test_ac_cch_003_chunk_from_tool_root_fp_records(tmp_path):
    r = tmp_path
    assert not (r / "gen").exists()

    fp_path = _tool_fp_records_path()
    assert fp_path.is_file(), str(fp_path)
    fp_records = _tool_fp_records_module(fp_path)

    a, _b = _conversations()
    result = conv_chunker.chunk_conversations([a], repo_root=str(r))

    text, chunks = result
    assert isinstance(text, str)
    assert len(chunks) == 1

    chunk = chunks[0]
    assert Path(inspect.getfile(type(chunk))).resolve() == fp_path.resolve()
    assert isinstance(chunk, fp_records.Chunk)
    assert field(chunk, "source_id") == "s"
    assert field(chunk, "index") == 0
    assert field(chunk, "start") == 0
    assert field(chunk, "end") == len(text)
    assert field(chunk, "text") == text
    assert field(chunk, "page") is None