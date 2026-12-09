# hotdocs-criterion: sha256:ec27c33d1e0f96d04a291d5d68404228d3f669d57eb3daa5d1f90b93ec613d77
from types import SimpleNamespace

import pytest

import conv_chunker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_a():
    return SimpleNamespace(
        source_id="s",
        conversation_id="c1",
        title="Launch",
        medium="email",
        participants=[SimpleNamespace(participant_id="ada@x", display_name="Ada")],
        messages=[
            SimpleNamespace(
                message_id="m1",
                sender="ada@x",
                sent_at="2025-03-01T09:00:00Z",
                location="message 1",
                text="Ship\nFriday?",
            ),
            SimpleNamespace(
                message_id="m2",
                sender="bo@x",
                sent_at=None,
                location="message 3",
                text="Yes.",
            ),
        ],
    )


def make_b():
    return SimpleNamespace(
        source_id="s",
        conversation_id="c2",
        title=None,
        medium="chat",
        participants=[],
        messages=[
            SimpleNamespace(
                message_id="m3",
                sender="slack:U1",
                sent_at=None,
                location="g/d.json message 1",
                text="ok",
            ),
        ],
    )


EXPECTED_TEXT = (
    "== Launch (email)\n"
    "[message 1] Ada 2025-03-01T09:00:00Z: Ship Friday?\n"
    "[message 3] bo@x: Yes.\n"
    "\n"
    "== c2 (chat)\n"
    "[g/d.json message 1] slack:U1: ok\n"
)


def ranges(chunks):
    return [(field(c, "start"), field(c, "end")) for c in chunks]


def check_chunks(text, chunks):
    for i, c in enumerate(chunks):
        assert field(c, "source_id") == "s"
        assert field(c, "index") == i
        assert field(c, "text") == text[field(c, "start"):field(c, "end")]
        assert field(c, "page") is None


def test_max_chars_72():
    rendered_text, _spans = conv_chunker.render([make_a(), make_b()])
    assert rendered_text == EXPECTED_TEXT
    assert len(rendered_text) == 140

    text, chunks = conv_chunker.chunk_conversations([make_a(), make_b()], max_chars=72)
    assert text == rendered_text
    chunks = list(chunks)
    assert len(chunks) == 2
    assert ranges(chunks) == [(0, 69), (69, 140)]
    check_chunks(text, chunks)
    assert field(chunks[0], "text") == text[0:69]
    assert field(chunks[1], "text") == text[69:140]


def test_max_chars_20():
    text, chunks = conv_chunker.chunk_conversations([make_a(), make_b()], max_chars=20)
    assert text == EXPECTED_TEXT
    chunks = list(chunks)
    assert ranges(chunks) == [(0, 18), (18, 69), (69, 92), (92, 106), (106, 140)]
    check_chunks(text, chunks)


def test_default_max_chars_one_chunk():
    text, chunks = conv_chunker.chunk_conversations([make_a(), make_b()])
    assert text == EXPECTED_TEXT
    chunks = list(chunks)
    assert len(chunks) == 1
    assert ranges(chunks) == [(0, 140)]
    check_chunks(text, chunks)


def test_no_conversations():
    text, chunks = conv_chunker.chunk_conversations([])
    assert text == ""
    assert list(chunks) == []


def test_mixed_source_ids_raise():
    other = SimpleNamespace(
        source_id="other",
        conversation_id="c3",
        title="Other",
        medium="chat",
        participants=[],
        messages=[
            SimpleNamespace(
                message_id="m9",
                sender="x",
                sent_at=None,
                location="message 1",
                text="hi",
            ),
        ],
    )
    with pytest.raises(ValueError):
        conv_chunker.chunk_conversations([make_a(), other])


def test_message_at():
    _text, spans = conv_chunker.render([make_a(), make_b()])
    results = [conv_chunker.message_at(spans, off) for off in (0, 18, 68, 69, 100, 139)]
    assert results == [None, "m1", "m1", "m2", None, "m3"]