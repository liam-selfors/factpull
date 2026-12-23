# hotdocs-criterion: sha256:a839d4b8b3493b5915a23196b91f7a0443b7c09bc3f4a6627cb06c5e20a9228d
"""AC-CHAT-004: conv-records is loaded from the tool root when <repo_root>/gen is absent."""

import json
import os
import zipfile

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_export(zip_path):
    channels = [{"id": "C1", "name": "g"}]
    day = [{"type": "message", "user": "U1", "text": "hello", "ts": "1735689600.0"}]
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("channels.json", json.dumps(channels))
        zf.writestr("g/2025-01-01.json", json.dumps(day))


def test_ac_chat_004_conv_records_loaded_from_tool_root(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(str(r)) == []

    zip_dir = tmp_path / "input"
    zip_dir.mkdir()
    zip_path = zip_dir / "w.zip"
    _write_export(str(zip_path))

    # Make sure the working directory offers no gen directory either.
    monkeypatch.chdir(str(r))

    result = chat_reader.read_slack_export(str(zip_path), "sources/w.zip", repo_root=str(r))

    conversations = list(result)
    assert len(conversations) == 1
    conv = conversations[0]

    messages = list(field(conv, "messages"))
    assert len(messages) == 1
    msg = messages[0]
    assert field(msg, "text") == "hello"
    assert field(msg, "sender") == "slack:U1"

    participants = list(field(conv, "participants"))
    assert len(participants) == 1
    p = participants[0]
    assert field(p, "participant_id") == "slack:U1"
    assert field(p, "display_name") == "U1"
    assert field(p, "email") is None
    assert field(p, "handle") is None

    # The records are conv-records' dataclasses, not plain dicts, showing the
    # dependency was actually loaded (from the tool root, since r has no gen).
    assert not isinstance(conv, dict)
    assert not isinstance(msg, dict)
    assert not isinstance(p, dict)
    assert hasattr(type(conv), "__dataclass_fields__")
    assert hasattr(type(msg), "__dataclass_fields__")
    assert hasattr(type(p), "__dataclass_fields__")

    # The test did not create anything under r.
    assert not (r / "gen").exists()