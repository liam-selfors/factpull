# hotdocs-criterion: sha256:a31badabed1aaa1d64c85b577542f7cca42c60d9eb33ac0bcf12b81b24399b62
import json
import os
import sys
import zipfile
from pathlib import Path

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_export(zip_path):
    channels = [{"id": "C1", "name": "g"}]
    day = [{"type": "message", "user": "U1", "text": "hello", "ts": "1735689600.0"}]
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("channels.json", json.dumps(channels))
        zf.writestr("g/2025-01-01.json", json.dumps(day))


def test_ac_chat_004_conv_records_loaded_from_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    zip_dir = tmp_path / "zips"
    zip_dir.mkdir()
    zip_path = zip_dir / "w.zip"
    _write_export(str(zip_path))

    result = chat_reader.read_slack_export(str(zip_path), "sources/w.zip", repo_root=str(r))

    assert len(result) == 1
    conv = result[0]

    messages = field(conv, "messages")
    assert len(messages) == 1
    msg = messages[0]
    assert field(msg, "text") == "hello"
    assert field(msg, "sender") == "slack:U1"

    participants = field(conv, "participants")
    assert len(participants) == 1
    p = participants[0]
    assert field(p, "participant_id") == "slack:U1"
    assert field(p, "display_name") == "U1"
    assert field(p, "email") is None
    assert field(p, "handle") is None

    # The records came from conv-records under the tool root: the parent of
    # the gen directory holding chat_reader.py.
    gen = next(
        q for q in Path(chat_reader.__file__).resolve().parents if q.name == "gen"
    )
    tool_dep_dir = (gen / "conv-records").resolve()
    assert (tool_dep_dir / "conv_records.py").is_file() or (
        tool_dep_dir / "conv_records" / "__init__.py"
    ).is_file()

    if not isinstance(p, dict):
        mod = sys.modules.get(type(p).__module__)
        mod_file = getattr(mod, "__file__", None) if mod is not None else None
        if mod_file:
            resolved = Path(mod_file).resolve()
            assert tool_dep_dir in resolved.parents
            assert str(r.resolve()) not in os.fspath(resolved)