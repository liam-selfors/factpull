# hotdocs-criterion: sha256:e9814f223b39b3e6c280d243a25258f787bea162ba00d292b04a7e13bdedeca5
"""AC-CCH-001: render builds the text and spans exactly as the interface states."""

import types

import conv_chunker


def _participant(participant_id, display_name):
    return types.SimpleNamespace(participant_id=participant_id, display_name=display_name)


def _message(message_id, sender, sent_at, location, text):
    return types.SimpleNamespace(
        message_id=message_id,
        sender=sender,
        sent_at=sent_at,
        location=location,
        text=text,
    )


def _conversation(source_id, conversation_id, title, medium, participants, messages):
    return types.SimpleNamespace(
        source_id=source_id,
        conversation_id=conversation_id,
        title=title,
        medium=medium,
        participants=participants,
        messages=messages,
    )


def _build():
    a = _conversation(
        "s",
        "c1",
        "Launch",
        "email",
        [_participant("ada@x", "Ada")],
        [
            _message("m1", "ada@x", "2025-03-01T09:00:00Z", "message 1", "Ship\nFriday?"),
            _message("m2", "bo@x", None, "message 3", "Yes."),
        ],
    )
    b = _conversation(
        "s",
        "c2",
        None,
        "chat",
        [],
        [_message("m3", "slack:U1", None, "g/d.json message 1", "ok")],
    )
    return a, b


def test_render_text_and_spans():
    a, b = _build()
    result = conv_chunker.render([a, b])
    text, spans = result

    expected_text = (
        "== Launch (email)\n"
        "[message 1] Ada 2025-03-01T09:00:00Z: Ship Friday?\n"
        "[message 3] bo@x: Yes.\n"
        "\n"
        "== c2 (chat)\n"
        "[g/d.json message 1] slack:U1: ok\n"
    )
    assert text == expected_text

    expected_spans = [("m1", 18, 69), ("m2", 69, 92), ("m3", 106, 140)]
    assert [tuple(s) for s in spans] == expected_spans


def test_render_spans_cover_whole_message_lines():
    a, b = _build()
    text, spans = conv_chunker.render([a, b])
    lines = {
        "m1": "[message 1] Ada 2025-03-01T09:00:00Z: Ship Friday?\n",
        "m2": "[message 3] bo@x: Yes.\n",
        "m3": "[g/d.json message 1] slack:U1: ok\n",
    }
    for span in spans:
        message_id, start, end = tuple(span)
        assert text[start:end] == lines[message_id]