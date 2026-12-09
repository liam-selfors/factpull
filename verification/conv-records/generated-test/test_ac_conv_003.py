# hotdocs-criterion: sha256:6571f388b5407753d15196f626b174aae62ba9c6788e04c63298564ad524b116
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
    )
    bo = conv_records.Participant(
        participant_id="bo@example.com",
        display_name="Bo",
    )
    msg1 = conv_records.Message(
        message_id="<m1@example.com>",
        conversation_id="<c1@example.com>",
        sender="ada@example.com",
        sent_at="2025-03-01T09:00:00Z",
        text="naïve\tdone",
        location="message 1",
    )
    conv1 = conv_records.Conversation(
        conversation_id="<c1@example.com>",
        source_id="sources/q1.mbox",
        medium="email",
        title="Café",
        started_at="2025-03-01T09:00:00Z",
        participants=[ada],
        messages=[msg1],
    )
    msg2 = conv_records.Message(
        message_id="chat-1",
        conversation_id="chat-conv-2",
        sender="bo@example.com",
        sent_at=None,
        text="hello",
    )
    conv2 = conv_records.Conversation(
        conversation_id="chat-conv-2",
        source_id="sources/chat.json",
        medium="chat",
        title="Other",
        participants=[bo],
        messages=[msg2],
    )
    return [conv1, conv2]


def test_round_trip_two_conversations_utf8_two_lines(tmp_path):
    conversations = _make_conversations()
    p = tmp_path / "conversations.jsonl"

    conv_records.write_conversations(conversations, str(p))
    result = conv_records.read_conversations(str(p))

    assert result == conversations
    assert len(result) == 2
    assert field(result[0], "title") == "Café"
    assert field(field(result[0], "messages")[0], "text") == "naïve\tdone"

    raw = p.read_bytes()
    content = raw.decode("utf-8")
    lines = content.split("\n")
    # Exactly two lines, each ending in "\n": splitting yields two parts plus a trailing empty string.
    assert content.count("\n") == 2
    assert content.endswith("\n")
    assert len(lines) == 3
    assert lines[2] == ""
    assert lines[0] != ""
    assert lines[1] != ""

    assert "Café" in content
    assert "Caf\u00e9".encode("utf-8") in raw
    assert "\\u00e9" not in content
    assert "\\u00E9" not in content


def test_invalid_json_line_reports_physical_line_number(tmp_path):
    valid = {
        "conversation_id": "<c1@example.com>",
        "source_id": "sources/q1.mbox",
        "medium": "email",
        "title": "Launch date",
        "started_at": None,
        "participants": [],
        "messages": [],
    }
    p = tmp_path / "bad.jsonl"
    text = json.dumps(valid, ensure_ascii=False) + "\n" + "\n" + "{not json" + "\n"
    p.write_text(text, encoding="utf-8")

    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.read_conversations(str(p))

    assert "3" in str(excinfo.value)


def test_empty_list_writes_empty_file(tmp_path):
    p = tmp_path / "empty.jsonl"

    conv_records.write_conversations([], str(p))

    assert p.exists()
    assert p.read_bytes() == b""
    assert conv_records.read_conversations(str(p)) == []