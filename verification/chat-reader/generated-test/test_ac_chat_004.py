# hotdocs-criterion: sha256:0fd37e495fca7dad51f7afb54e261a19aed8577c3463b80f05e8f2c1f3bd30e7
import json
import zipfile

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_zip(zip_path):
    channels = [{"id": "C1", "name": "g"}]
    day = [{"type": "message", "user": "U1", "text": "hello", "ts": "1735689600.0"}]
    with zipfile.ZipFile(str(zip_path), "w") as zf:
        zf.writestr("channels.json", json.dumps(channels))
        zf.writestr("g/2025-01-01.json", json.dumps(day))


def test_conv_records_loaded_from_tool_root_when_repo_root_has_no_gen(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert list(r.iterdir()) == []
    assert not (r / "gen").exists()

    archive_dir = tmp_path / "archive"
    archive_dir.mkdir()
    zip_path = archive_dir / "w.zip"
    _make_zip(zip_path)

    conversations = chat_reader.read_slack_export(
        str(zip_path), "sources/w.zip", repo_root=str(r)
    )

    assert len(conversations) == 1
    conv = conversations[0]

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

    # The repo root must remain without a gen directory.
    assert not (r / "gen").exists()