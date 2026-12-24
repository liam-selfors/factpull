# hotdocs-criterion: sha256:00f2d4d94fa1d6ee2024eecaeb720bc94b78c38bdf5ca723eb15ef4b3bc5c3eb
import json
import zipfile

import pytest

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def participant_tuple(p):
    return (
        field(p, "participant_id"),
        field(p, "display_name"),
        field(p, "email"),
        field(p, "handle"),
    )


def build_export(path):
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
        {"type": "message", "user": "U1", "text": "Ship Friday? <@U2>",
         "ts": "1740823200.000100"},
        {"type": "message", "subtype": "channel_join", "user": "U2",
         "text": "joined", "ts": "1740823100.000000"},
        {"type": "message", "user": "U2", "text": "Yes &amp; done",
         "ts": "1740823500.000200", "thread_ts": "1740823200.000100"},
    ]
    day2 = [
        {"type": "message", "user": "U9", "text": "late reply",
         "ts": "1740900000.000000", "thread_ts": "1740823200.000100"},
        {"type": "message", "bot_id": "B1",
         "text": "<https://x.io|build> passed", "ts": "1740899000.000000"},
    ]
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("channels.json", json.dumps(channels))
        zf.writestr("users.json", json.dumps(users))
        zf.writestr("launch/2025-03-01.json", json.dumps(day1))
        zf.writestr("launch/2025-03-02.json", json.dumps(day2))


def test_reads_participants_and_skips_join(tmp_path):
    zpath = tmp_path / "ws.zip"
    build_export(zpath)

    conversations = chat_reader.read_slack_export(
        str(zpath), "sources/ws.zip", repo_root=str(tmp_path)
    )
    assert len(conversations) >= 1

    first = conversations[0]
    participants = [participant_tuple(p) for p in field(first, "participants")]
    assert participants == [
        ("slack:U1", "Ada Lovelace", "ada@example.com", "ada"),
        ("slack:U2", "Bo", None, "bo"),
        ("slack:U9", "U9", None, None),
    ]

    for conv in conversations:
        for message in field(conv, "messages"):
            assert field(message, "text") != "joined"


def test_rejects_non_exports(tmp_path):
    readme_zip = tmp_path / "readme_only.zip"
    with zipfile.ZipFile(readme_zip, "w") as zf:
        zf.writestr("readme.txt", "just a readme\n")

    not_zip = tmp_path / "notes.zip"
    not_zip.write_text("these are plain notes, not a zip\n", encoding="utf-8")

    for p in (readme_zip, not_zip):
        with pytest.raises(chat_reader.ChatReadError) as excinfo:
            chat_reader.read_slack_export(
                str(p), "sources/" + p.name, repo_root=str(tmp_path)
            )
        assert "Slack export" in str(excinfo.value)