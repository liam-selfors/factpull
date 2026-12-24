# hotdocs-criterion: sha256:bc54d56b1197ac38d763d91a84728991607926db1cb5f071d018c17ceb46bb81
import json
import zipfile

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_zip(path):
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
        {"type": "message", "bot_id": "B1", "text": "<https://x.io|build> passed",
         "ts": "1740899000.000000"},
    ]
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("channels.json", json.dumps(channels).encode("utf-8"))
        zf.writestr("users.json", json.dumps(users).encode("utf-8"))
        zf.writestr("launch/2025-03-01.json", json.dumps(day1).encode("utf-8"))
        zf.writestr("launch/2025-03-02.json", json.dumps(day2).encode("utf-8"))


def assert_message(msg, expected):
    for name, value in expected.items():
        assert field(msg, name) == value, (name, field(msg, name), value)


def test_ac_chat_002(tmp_path):
    zpath = tmp_path / "ws.zip"
    build_zip(str(zpath))
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    convs = chat_reader.read_slack_export(
        str(zpath), "sources/ws.zip", repo_root=str(repo_root)
    )

    assert len(convs) == 2
    first, second = convs

    assert field(first, "conversation_id") == "C1/2025-03-01"
    assert field(first, "title") == "#launch 2025-03-01"
    assert field(second, "conversation_id") == "C1/2025-03-02"
    assert field(second, "title") == "#launch 2025-03-02"
    for conv in convs:
        assert field(conv, "medium") == "chat"
        assert field(conv, "source_id") == "sources/ws.zip"

    msgs = field(first, "messages")
    assert len(msgs) == 3
    assert_message(msgs[0], {
        "message_id": "C1/1740823200.000100",
        "conversation_id": "C1/2025-03-01",
        "sender": "slack:U1",
        "sent_at": "2025-03-01T10:00:00Z",
        "reply_to": None,
        "text": "Ship Friday? @Bo",
        "location": "launch/2025-03-01.json message 1",
    })
    assert_message(msgs[1], {
        "message_id": "C1/1740823500.000200",
        "conversation_id": "C1/2025-03-01",
        "sender": "slack:U2",
        "sent_at": "2025-03-01T10:05:00Z",
        "reply_to": "C1/1740823200.000100",
        "text": "Yes & done",
        "location": "launch/2025-03-01.json message 3",
    })
    assert_message(msgs[2], {
        "message_id": "C1/1740900000.000000",
        "sender": "slack:U9",
        "reply_to": "C1/1740823200.000100",
    })

    assert field(first, "started_at") == "2025-03-01T10:00:00Z"
    participants = field(first, "participants")
    assert len(participants) >= 1
    last = participants[-1]
    assert field(last, "participant_id") == "slack:U9"
    assert field(last, "display_name") == "U9"
    assert field(last, "email") is None
    assert field(last, "handle") is None

    msgs2 = field(second, "messages")
    assert len(msgs2) == 1
    assert field(msgs2[0], "sender") == "slack:B1"
    assert field(msgs2[0], "text") == "build passed"


def test_ac_chat_002_format_ts():
    assert chat_reader.format_ts("1740823200.999999") == "2025-03-01T10:00:00Z"