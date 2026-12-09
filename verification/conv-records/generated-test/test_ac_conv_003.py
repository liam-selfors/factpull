# hotdocs-criterion: sha256:768e76d7895711cbcd106c89ff9df2c310cfdff4111f9fd69068dab7e99defcc
import json

import pytest

import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_conversations():
    ada = conv_records.Participant(
        participant_id="ada@example.com",
        display_name="Ada Lovelace",
        email="ada@example.com",
        handle=None,
    )
    bo = conv_records.Participant(
        participant_id="bo@example.com",
        display_name="Bo",
    )
    m1 = conv_records.Message(
        message_id="<m1@example.com>",
        conversation_id="<c1@example.com>",
        sender="ada@example.com",
        sent_at="2025-03-01T09:00:00Z",
        start_seconds=None,
        end_seconds=None,
        reply_to=None,
        text="naïve\tdone",
        location="message 1",
    )
    c1 = conv_records.Conversation(
        conversation_id="<c1@example.com>",
        source_id="sources/q1.mbox",
        medium="email",
        title="Café",
        started_at="2025-03-01T09:00:00Z",
        participants=[ada],
        messages=[m1],
    )
    m2 = conv_records.Message(
        message_id="msg-2",
        conversation_id="conv-2",
        sender="bo@example.com",
        sent_at=None,
        start_seconds=1.5,
        end_seconds=3.25,
        reply_to=None,
        text="Agreed, ship on Friday.",
        location="utterance 1",
    )
    c2 = conv_records.Conversation(
        conversation_id="conv-2",
        source_id="sources/meeting.txt",
        medium="meeting",
        title="Standup",
        started_at=None,
        participants=[bo],
        messages=[m2],
    )
    return [c1, c2]


def test_round_trip_two_conversations_utf8_lines(tmp_path):
    conversations = _make_conversations()
    p = tmp_path / "conversations.jsonl"

    conv_records.write_conversations(conversations, str(p))
    result = conv_records.read_conversations(str(p))

    assert result == _make_conversations()
    assert len(result) == 2
    assert [conv_records.to_dict(c) for c in result] == [
        conv_records.to_dict(c) for c in _make_conversations()
    ]
    assert field(result[0], "title") == "Café"
    assert field(field(result[0], "messages")[0], "text") == "naïve\tdone"

    raw = p.read_bytes()
    content = raw.decode("utf-8")
    assert content.count("\n") == 2
    assert content.endswith("\n")
    lines = content.split("\n")
    assert len(lines) == 3 and lines[2] == ""
    assert lines[0] != "" and lines[1] != ""
    for line in lines[:2]:
        json.loads(line)

    assert "Café" in content
    assert "Café".encode("utf-8") in raw
    assert "\\u00e9" not in content
    assert "\\u00E9" not in content


def test_invalid_json_line_names_line_number(tmp_path):
    valid = {
        "conversation_id": "conv-1",
        "source_id": "sources/chat.json",
        "medium": "chat",
        "title": None,
        "started_at": None,
        "participants": [],
        "messages": [],
    }
    p = tmp_path / "bad.jsonl"
    p.write_bytes(
        (json.dumps(valid, ensure_ascii=False) + "\n" + "\n" + "{not json" + "\n").encode("utf-8")
    )

    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.read_conversations(str(p))
    assert "3" in str(excinfo.value)


def test_empty_list_writes_empty_file(tmp_path):
    p = tmp_path / "empty.jsonl"

    conv_records.write_conversations([], str(p))

    assert p.exists()
    assert p.read_bytes() == b""
    assert conv_records.read_conversations(str(p)) == []