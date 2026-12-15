# hotdocs-criterion: sha256:273c656508725169525161f6eaac70a10d2374d3b06f11327b41aaf2ec6ff87b
import json

import pytest

import conv_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_conversations():
    c1 = conv_records.Conversation(
        conversation_id="<c1@example.com>",
        source_id="sources/q1.mbox",
        medium="email",
        title="Café",
        started_at="2025-03-01T09:00:00Z",
        participants=[
            conv_records.Participant(
                participant_id="ada@example.com",
                display_name="Ada Lovelace",
                email="ada@example.com",
                handle=None,
            )
        ],
        messages=[
            conv_records.Message(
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
        ],
    )
    c2 = conv_records.Conversation(
        conversation_id="chat-2",
        source_id="sources/chat.jsonl",
        medium="chat",
        title="Second",
        started_at=None,
        participants=[
            conv_records.Participant(
                participant_id="bo",
                display_name="Bo",
            )
        ],
        messages=[
            conv_records.Message(
                message_id="m-2",
                conversation_id="chat-2",
                sender="bo",
                text="hello",
            )
        ],
    )
    return [c1, c2]


def test_round_trip_utf8_two_lines(tmp_path):
    conversations = make_conversations()
    p = str(tmp_path / "conversations.jsonl")

    conv_records.write_conversations(conversations, p)
    result = conv_records.read_conversations(p)

    assert result == conversations
    assert len(result) == 2
    assert field(result[0], "title") == "Café"
    assert field(field(result[0], "messages")[0], "text") == "naïve\tdone"

    with open(p, "rb") as f:
        raw = f.read()
    content = raw.decode("utf-8")
    lines = content.splitlines(keepends=True)
    assert len(lines) == 2
    for line in lines:
        assert line.endswith("\n")
    assert content.count("\n") == 2

    assert "Café" in content
    assert "Café".encode("utf-8") in raw
    assert "\\u00e9" not in content
    assert "\\u00E9" not in content


def test_invalid_json_line_reports_physical_line_number(tmp_path):
    conversations = make_conversations()
    valid_line = json.dumps(conv_records.to_dict(conversations[1]), ensure_ascii=False)
    p = tmp_path / "bad.jsonl"
    p.write_text(valid_line + "\n" + "\n" + "{not json" + "\n", encoding="utf-8")

    with pytest.raises(conv_records.ConversationFormatError) as excinfo:
        conv_records.read_conversations(str(p))
    assert "3" in str(excinfo.value)


def test_empty_list_writes_empty_file(tmp_path):
    p = tmp_path / "empty.jsonl"

    conv_records.write_conversations([], str(p))

    assert p.exists()
    assert p.read_bytes() == b""
    assert conv_records.read_conversations(str(p)) == []