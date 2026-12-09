# hotdocs-criterion: sha256:ddc4b88cc59d46b83173e1a99a983d34162091b2a80d15ab449b9fdc3874a41a
import json

import pytest

import conv_records


def make_conversations():
    ada = conv_records.Participant(
        participant_id="ada@example.com",
        display_name="Ada Lovelace",
        email="ada@example.com",
        handle=None,
    )
    bo = conv_records.Participant(
        participant_id="bo",
        display_name="Bo",
        email=None,
        handle="bo",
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
        message_id="chat-1",
        conversation_id="chat-conv",
        sender="bo",
        sent_at=None,
        start_seconds=None,
        end_seconds=None,
        reply_to=None,
        text="hello",
        location="line 1",
    )
    c2 = conv_records.Conversation(
        conversation_id="chat-conv",
        source_id="sources/chat.txt",
        medium="chat",
        title=None,
        started_at=None,
        participants=[bo],
        messages=[m2],
    )
    return [c1, c2]


def test_round_trip_two_conversations_utf8_two_lines(tmp_path):
    conversations = make_conversations()
    p = tmp_path / "conversations.jsonl"

    conv_records.write_conversations(conversations, str(p))
    result = conv_records.read_conversations(str(p))

    assert result == make_conversations()
    assert len(result) == 2

    raw = p.read_bytes()
    content = raw.decode("utf-8")
    assert content.count("\n") == 2
    assert content.endswith("\n")
    lines = content.split("\n")
    assert len(lines) == 3
    assert lines[2] == ""
    assert lines[0] != ""
    assert lines[1] != ""

    assert "Café" in content
    assert "Café".encode("utf-8") in raw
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
    p.write_text(
        json.dumps(valid, ensure_ascii=False) + "\n" + "\n" + "{not json" + "\n",
        encoding="utf-8",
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