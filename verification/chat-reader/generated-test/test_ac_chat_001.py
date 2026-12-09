# hotdocs-criterion: sha256:d24be04612f861a07b39f98d7014f20f48e0f89563d04fb7de7c753a53f1f68b
import json
import zipfile

import pytest

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_export(path):
    channels = [{"id": "C1", "name": "launch"}]
    users = [
        {
            "id": "U1",
            "name": "ada",
            "real_name": "Ada Lovelace",
            "profile": {"display_name": "", "email": "ada@example.com"},
        },
        {
            "id": "U2",
            "name": "bo",
            "real_name": "",
            "profile": {"display_name": "Bo"},
        },
    ]
    day1 = [
        {"type": "message", "user": "U1", "text": "Ship Friday? <@U2>", "ts": "1740823200.000100"},
        {"type": "message", "subtype": "channel_join", "user": "U2", "text": "joined", "ts": "1740823100.000000"},
        {
            "type": "message",
            "user": "U2",
            "text": "Yes &amp; done",
            "ts": "1740823500.000200",
            "thread_ts": "1740823200.000100",
        },
    ]
    day2 = [
        {
            "type": "message",
            "user": "U9",
            "text": "late reply",
            "ts": "1740900000.000000",
            "thread_ts": "1740823200.000100",
        },
        {"type": "message", "bot_id": "B1", "text": "<https://x.io|build> passed", "ts": "1740899000.000000"},
    ]
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("channels.json", json.dumps(channels))
        zf.writestr("users.json", json.dumps(users))
        zf.writestr("launch/2025-03-01.json", json.dumps(day1))
        zf.writestr("launch/2025-03-02.json", json.dumps(day2))


def _participant_tuple(p):
    return (
        field(p, "participant_id"),
        field(p, "display_name"),
        field(p, "email"),
        field(p, "handle"),
    )


def test_reads_users_channels_and_day_files(tmp_path):
    path = tmp_path / "ws.zip"
    _build_export(path)

    conversations = chat_reader.read_slack_export(str(path), "sources/ws.zip")

    assert len(conversations) >= 1
    first = conversations[0]
    participants = [_participant_tuple(p) for p in field(first, "participants")]
    assert len(participants) >= 2
    assert participants[0] == ("slack:U1", "Ada Lovelace", "ada@example.com", "ada")
    assert participants[1] == ("slack:U2", "Bo", None, "bo")

    for conv in conversations:
        for msg in field(conv, "messages"):
            assert field(msg, "text") != "joined"


def test_zip_without_channels_json_is_rejected(tmp_path):
    path = tmp_path / "readme_only.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("readme.txt", "hello")

    with pytest.raises(chat_reader.ChatReadError) as excinfo:
        chat_reader.read_slack_export(str(path), "sources/readme_only.zip")
    assert "Slack export" in str(excinfo.value)


def test_non_zip_file_is_rejected(tmp_path):
    path = tmp_path / "notes.zip"
    path.write_bytes(b"this is not a zip file at all\n")

    with pytest.raises(chat_reader.ChatReadError) as excinfo:
        chat_reader.read_slack_export(str(path), "sources/notes.zip")
    assert "Slack export" in str(excinfo.value)