# hotdocs-criterion: sha256:dee33f4746d2f1605f4ac6a24b69d71a302f71ec05b2ca493576c3bce26e1ce4
import json
import zipfile
from pathlib import Path

import chat_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    here = Path(chat_reader.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _build_zip(path):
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


def test_read_slack_export_builds_and_groups_messages(tmp_path):
    zpath = tmp_path / "ws.zip"
    _build_zip(str(zpath))

    convs = chat_reader.read_slack_export(str(zpath), "sources/ws.zip", repo_root=_repo_root())
    convs = list(convs)

    assert len(convs) == 2
    first, second = convs

    assert field(first, "conversation_id") == "C1/2025-03-01"
    assert field(first, "title") == "#launch 2025-03-01"
    assert field(second, "conversation_id") == "C1/2025-03-02"
    assert field(second, "title") == "#launch 2025-03-02"
    for c in convs:
        assert field(c, "medium") == "chat"
        assert field(c, "source_id") == "sources/ws.zip"

    msgs = list(field(first, "messages"))
    assert len(msgs) == 3

    expected = [
        {
            "message_id": "C1/1740823200.000100",
            "conversation_id": "C1/2025-03-01",
            "sender": "slack:U1",
            "sent_at": "2025-03-01T10:00:00Z",
            "reply_to": None,
            "text": "Ship Friday? @Bo",
            "location": "launch/2025-03-01.json message 1",
        },
        {
            "message_id": "C1/1740823500.000200",
            "conversation_id": "C1/2025-03-01",
            "sender": "slack:U2",
            "sent_at": "2025-03-01T10:05:00Z",
            "reply_to": "C1/1740823200.000100",
            "text": "Yes & done",
            "location": "launch/2025-03-01.json message 3",
        },
    ]
    for msg, exp in zip(msgs[:2], expected):
        for name, value in exp.items():
            assert field(msg, name) == value, name

    third = msgs[2]
    assert field(third, "message_id") == "C1/1740900000.000000"
    assert field(third, "sender") == "slack:U9"
    assert field(third, "reply_to") == "C1/1740823200.000100"

    assert field(first, "started_at") == "2025-03-01T10:00:00Z"
    participants = list(field(first, "participants"))
    last = participants[-1]
    assert field(last, "participant_id") == "slack:U9"
    assert field(last, "display_name") == "U9"
    assert field(last, "email") is None
    assert field(last, "handle") is None

    msgs2 = list(field(second, "messages"))
    assert len(msgs2) == 1
    assert field(msgs2[0], "sender") == "slack:B1"
    assert field(msgs2[0], "text") == "build passed"


def test_format_ts_drops_fraction():
    assert chat_reader.format_ts("1740823200.999999") == "2025-03-01T10:00:00Z"