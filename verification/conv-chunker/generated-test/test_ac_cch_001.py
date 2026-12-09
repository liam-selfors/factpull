# hotdocs-criterion: sha256:7cc945a66a5fcd98e048bb6bf13109fd27cd5c6fec1e0975d5a764ee79c227fc
from types import SimpleNamespace

import conv_chunker


def _conversations():
    m1 = SimpleNamespace(
        message_id="m1",
        sender="ada@x",
        sent_at="2025-03-01T09:00:00Z",
        location="message 1",
        text="Ship\nFriday?",
    )
    m2 = SimpleNamespace(
        message_id="m2",
        sender="bo@x",
        sent_at=None,
        location="message 3",
        text="Yes.",
    )
    m3 = SimpleNamespace(
        message_id="m3",
        sender="slack:U1",
        sent_at=None,
        location="g/d.json message 1",
        text="ok",
    )
    a = SimpleNamespace(
        source_id="s",
        conversation_id="c1",
        title="Launch",
        medium="email",
        participants=[SimpleNamespace(participant_id="ada@x", display_name="Ada")],
        messages=[m1, m2],
    )
    b = SimpleNamespace(
        source_id="s",
        conversation_id="c2",
        title=None,
        medium="chat",
        participants=[],
        messages=[m3],
    )
    return [a, b]


def test_render_builds_text_and_spans():
    result = conv_chunker.render(_conversations())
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
    text, spans = conv_chunker.render(_conversations())
    lines = {
        "m1": "[message 1] Ada 2025-03-01T09:00:00Z: Ship Friday?\n",
        "m2": "[message 3] bo@x: Yes.\n",
        "m3": "[g/d.json message 1] slack:U1: ok\n",
    }
    for message_id, start, end in (tuple(s) for s in spans):
        assert text[start:end] == lines[message_id]