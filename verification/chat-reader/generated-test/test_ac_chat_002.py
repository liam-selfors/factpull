# hotdocs-criterion: sha256:51a63a4ecf3330b0a7db6e7350badc082afe1e306639da8fd873027d64b78756
import json
import zipfile

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CHANNELS = [{"id": "C1", "name": "launch"}]

USERS = [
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

DAY1 = [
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

DAY2 = [
    {
        "type": "message",
        "user": "U9",
        "text": "late reply",
        "ts": "1740900000.000000",
        "thread_ts": "1740823200.000100",
    },
    {"type": "message", "bot_id": "B1", "text": "<https://x.io|build> passed", "ts": "1740899000.000000"},
]


def build_zip(tmp_path):
    zip_path = tmp_path / "ws.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("channels.json", json.dumps(CHANNELS))
        zf.writestr("users.json", json.dumps(USERS))
        zf.writestr("launch/2025-03-01.json", json.dumps(DAY1))
        zf.writestr("launch/2025-03-02.json", json.dumps(DAY2))
    return str(zip_path)


def assert_message(msg, expected):
    for name, value in expected.items():
        assert field(msg, name) == value, (name, field(msg, name), value)


def test_ac_chat_002_read_slack_export(tmp_path):
    path = build_zip(tmp_path)

    conversations = chat_reader.read_slack_export(path, "sources/ws.zip")

    assert len(conversations) == 2
    first, second = conversations

    assert field(first, "conversation_id") == "C1/2025-03-01"
    assert field(first, "title") == "#launch 2025-03-01"
    assert field(second, "conversation_id") == "C1/2025-03-02"
    assert field(second, "title") == "#launch 2025-03-02"
    for conv in conversations:
        assert field(conv, "medium") == "chat"
        assert field(conv, "source_id") == "sources/ws.zip"

    first_messages = list(field(first, "messages"))
    assert len(first_messages) == 3

    assert_message(
        first_messages[0],
        {
            "message_id": "C1/1740823200.000100",
            "conversation_id": "C1/2025-03-01",
            "sender": "slack:U1",
            "sent_at": "2025-03-01T10:00:00Z",
            "reply_to": None,
            "text": "Ship Friday? @Bo",
            "location": "launch/2025-03-01.json message 1",
        },
    )
    assert_message(
        first_messages[1],
        {
            "message_id": "C1/1740823500.000200",
            "conversation_id": "C1/2025-03-01",
            "sender": "slack:U2",
            "sent_at": "2025-03-01T10:05:00Z",
            "reply_to": "C1/1740823200.000100",
            "text": "Yes & done",
            "location": "launch/2025-03-01.json message 3",
        },
    )
    assert_message(
        first_messages[2],
        {
            "message_id": "C1/1740900000.000000",
            "sender": "slack:U9",
            "reply_to": "C1/1740823200.000100",
        },
    )

    assert field(first, "started_at") == "2025-03-01T10:00:00Z"

    participants = list(field(first, "participants"))
    assert participants, "first conversation has no participants"
    last = participants[-1]
    assert field(last, "participant_id") == "slack:U9"
    assert field(last, "display_name") == "U9"
    assert field(last, "email") is None
    assert field(last, "handle") is None

    second_messages = list(field(second, "messages"))
    assert len(second_messages) == 1
    assert field(second_messages[0], "sender") == "slack:B1"
    assert field(second_messages[0], "text") == "build passed"


def test_ac_chat_002_format_ts():
    assert chat_reader.format_ts("1740823200.999999") == "2025-03-01T10:00:00Z"