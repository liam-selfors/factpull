# hotdocs-criterion: sha256:0bc4fb184f0ee5f0c12a392bf48753c825334011b2ed648ee57901e8ce139791
"""AC-CCH-004: layout 2 renders labels and cuts text into content-defined segments."""

from types import SimpleNamespace

import pytest

import conv_chunker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SOURCE_ID = "g/d.json"


def _participant(participant_id, display_name):
    return SimpleNamespace(participant_id=participant_id, display_name=display_name)


def _message(message_id, sender, sent_at, location, text):
    return SimpleNamespace(
        message_id=message_id,
        sender=sender,
        sent_at=sent_at,
        location=location,
        text=text,
    )


def _conversation(conversation_id, title, medium, participants, messages):
    return SimpleNamespace(
        source_id=SOURCE_ID,
        conversation_id=conversation_id,
        title=title,
        medium=medium,
        participants=participants,
        messages=messages,
    )


def _conversations():
    a = _conversation(
        "c1",
        "Launch",
        "email",
        [_participant("ada@x", "Ada")],
        [
            _message("m1", "ada@x", "2025-03-01T09:00:00Z", "message 1", "Ship Friday?"),
            _message("m2", "bo@x", None, "message 2", "Yes."),
        ],
    )
    b = _conversation(
        "c2",
        None,
        "chat",
        [],
        [
            _message("m3", "slack:U1", None, "g/d.json message 3", "ok"),
        ],
    )
    return a, b


EXPECTED_TEXT = (
    "== Launch (email)\n"
    "Ada 2025-03-01T09:00:00Z: Ship Friday?\n"
    "bo@x: Yes.\n"
    "\n"
    "== c2 (chat)\n"
    "[g/d.json] slack:U1: ok\n"
)


def test_label_removes_counted_parts():
    inputs = [
        "message 12",
        "help/2019-01-02.json message 185",
        "page 3, paragraph 2",
        "paragraph 7",
        "table 2, row 5",
        "00:01:02.500",
        "message board",
        None,
    ]
    expected = [
        "",
        "help/2019-01-02.json",
        "page 3",
        "",
        "",
        "00:01:02.500",
        "message board",
        "",
    ]
    assert [conv_chunker.label(x) for x in inputs] == expected


def test_render_layout_2_text_and_spans():
    a, b = _conversations()
    text, spans = conv_chunker.render([a, b])
    assert text == EXPECTED_TEXT
    spans = [tuple(s) for s in spans]
    assert spans == [("m1", 18, 57), ("m2", 57, 68), ("m3", 82, 106)]
    # each span covers its message's whole line, newline included
    lines = {
        "m1": "Ada 2025-03-01T09:00:00Z: Ship Friday?\n",
        "m2": "bo@x: Yes.\n",
        "m3": "[g/d.json] slack:U1: ok\n",
    }
    for message_id, start, end in spans:
        assert text[start:end] == lines[message_id]


def _check_chunks(text, chunks, expected_ranges):
    assert text == EXPECTED_TEXT
    ranges = [(field(c, "start"), field(c, "end")) for c in chunks]
    assert ranges == expected_ranges
    for i, c in enumerate(chunks):
        assert field(c, "index") == i
        assert field(c, "source_id") == SOURCE_ID
        assert field(c, "text") == text[field(c, "start"):field(c, "end")]
        assert field(c, "page") is None


def test_chunk_conversations_max_chars_40():
    a, b = _conversations()
    text, chunks = conv_chunker.chunk_conversations([a, b], max_chars=40)
    _check_chunks(text, chunks, [(0, 18), (18, 57), (57, 69), (69, 106)])


def test_chunk_conversations_default_max_chars():
    a, b = _conversations()
    text, chunks = conv_chunker.chunk_conversations([a, b])
    _check_chunks(text, chunks, [(0, 69), (69, 106)])


def test_chunk_conversations_unknown_layout_raises():
    a, b = _conversations()
    with pytest.raises(ValueError):
        conv_chunker.chunk_conversations([a, b], layout=3)