# hotdocs-criterion: sha256:49f6e43ab6fe7e54f483ec2f6a20b8ab2c42eb15e785f169f38b7f91c0f342b1
"""AC-CCH-001: render(layout=1) builds the exact text and message spans (R-CCH-001)."""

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
    a = SimpleNamespace(
        source_id="s",
        conversation_id="c1",
        title="Launch",
        medium="email",
        participants=[SimpleNamespace(participant_id="ada@x", display_name="Ada")],
        messages=[m1, m2],
    )
    m3 = SimpleNamespace(
        message_id="m3",
        sender="slack:U1",
        sent_at=None,
        location="g/d.json message 1",
        text="ok",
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


EXPECTED_TEXT = (
    "== Launch (email)\n"
    "[message 1] Ada 2025-03-01T09:00:00Z: Ship Friday?\n"
    "[message 3] bo@x: Yes.\n"
    "\n"
    "== c2 (chat)\n"
    "[g/d.json message 1] slack:U1: ok\n"
)

EXPECTED_SPANS = [("m1", 18, 69), ("m2", 69, 92), ("m3", 106, 140)]


def test_render_layout_1_text_and_spans():
    result = conv_chunker.render(_conversations(), layout=1)
    text, spans = result

    assert text == EXPECTED_TEXT

    normalized = [tuple(s) for s in spans]
    assert normalized == EXPECTED_SPANS


def test_render_layout_1_spans_cover_whole_message_lines():
    text, spans = conv_chunker.render(_conversations(), layout=1)
    for span in spans:
        _mid, start, end = tuple(span)
        line = text[start:end]
        assert line.endswith("\n")
        assert line.count("\n") == 1
        assert line.startswith("[")