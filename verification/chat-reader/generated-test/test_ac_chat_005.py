# hotdocs-criterion: sha256:2fc739bbad3b4870bc383eb67ccd925f0f18048d97e75751036edb04f2c1b92a
import importlib.util
import json
import os
import sys
import zipfile
from pathlib import Path

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(
        p for p in Path(chat_reader.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _text_decoder(tool_root):
    base = tool_root / "gen" / "text-decoder"
    flat = base / "text_decoder.py"
    path = flat if flat.is_file() else base / "text_decoder" / "__init__.py"
    existing = sys.modules.get("text_decoder")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "text_decoder")


def _build_zip(zip_path, day_bytes):
    with zipfile.ZipFile(str(zip_path), "w") as zf:
        zf.writestr(
            "channels.json",
            json.dumps([{"id": "C1", "name": "launch"}]).encode("utf-8"),
        )
        zf.writestr("launch/2025-03-01.json", day_bytes)


def _all_messages(conversations):
    messages = []
    for conv in conversations:
        messages.extend(field(conv, "messages"))
    return messages


def test_ac_chat_005_day_files_are_decoded_through_text_decoder(tmp_path):
    tool_root = _tool_root()
    text_decoder = _text_decoder(tool_root)
    repo_root = str(tool_root)

    # Damaged UTF-8: the unreadable byte becomes a lone surrogate.
    ws = tmp_path / "ws.zip"
    _build_zip(
        ws,
        b'[{"type": "message", "user": "U1", "text": "Caf\xc3\xa9 ship \xff Friday", '
        b'"ts": "1740823200.000100"}]',
    )
    conversations = chat_reader.read_slack_export(
        str(ws), "sources/ws.zip", repo_root=repo_root
    )
    messages = _all_messages(conversations)
    assert len(messages) == 1
    assert field(messages[0], "text") == "Caf\u00e9 ship \udcff Friday"

    # cp1252 day file, recorded in text-decoder's reads().
    text_decoder.reset_reads()
    old = tmp_path / "old.zip"
    _build_zip(
        old,
        b'[{"type": "message", "user": "U1", "text": "Jos\xe9 ships", '
        b'"ts": "1740823200.000100"}]',
    )
    old_path = str(old)
    conversations = chat_reader.read_slack_export(
        old_path, "sources/old.zip", repo_root=repo_root
    )
    messages = _all_messages(conversations)
    assert len(messages) == 1
    assert field(messages[0], "text") == "Jos\u00e9 ships"
    assert [old_path, "launch/2025-03-01.json", "cp1252"] in text_decoder.reads()