# hotdocs-criterion: sha256:fae241fe1d4d9a2a7b33be79547bd44c56262535680c3ce4fe9d5e0dd43ed8f7
import json
import zipfile
from pathlib import Path

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_zip(path):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("channels.json", json.dumps([{"id": "C1", "name": "g"}]))
        zf.writestr(
            "g/2025-01-01.json",
            json.dumps(
                [
                    {
                        "type": "message",
                        "user": "U1",
                        "text": "hello",
                        "ts": "1735689600.0",
                    }
                ]
            ),
        )


def test_ac_chat_004_conv_records_loaded_from_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    zdir = tmp_path / "zips"
    zdir.mkdir()
    zpath = zdir / "w.zip"
    _make_zip(zpath)

    result = chat_reader.read_slack_export(str(zpath), "sources/w.zip", repo_root=str(r))

    assert isinstance(result, list)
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

    # The conversation is a real conv-records record (not a dict), loaded
    # from the tool root, since r has no gen directory.
    assert not isinstance(conv, dict)
    assert not isinstance(p, dict)
    assert type(p).__name__ == "Participant"
    assert type(conv).__name__ == "Conversation"
    assert type(msg).__name__ == "Message"

    # r is left without a gen directory.
    assert not (r / "gen").exists()