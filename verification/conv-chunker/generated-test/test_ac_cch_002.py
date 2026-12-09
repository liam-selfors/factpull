# hotdocs-criterion: sha256:7844ab76b1128d50151a65c7a4bf409272dab1f11d559acf8b012ba40fb4c625
"""AC-CCH-002: chunk_conversations cuts text at line starts, greedily packed;
message_at maps offsets to message ids."""

import types

import pytest

import conv_chunker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def ns(**kwargs):
    return types.SimpleNamespace(**kwargs)


def make_a():
    return ns(
        source_id="s",
        conversation_id="c1",
        title="Launch",
        medium="email",
        participants=[ns(participant_id="ada@x", display_name="Ada")],
        messages=[
            ns(
                message_id="m1",
                sender="ada@x",
                sent_at="2025-03-01T09:00:00Z",
                location="message 1",
                text="Ship\nFriday?",
            ),
            ns(
                message_id="m2",
                sender="bo@x",
                sent_at=None,
                location="message 3",
                text="Yes.",
            ),
        ],
    )


def make_b(source_id="s"):
    return ns(
        source_id=source_id,
        conversation_id="c2",
        title=None,
        medium="chat",
        participants=[],
        messages=[
            ns(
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


def test_render_text_matches_expected_layout():
    text, _spans = conv_chunker.render([make_a(), make_b()])
    assert text == EXPECTED_TEXT
    assert len(text) == 140


def test_chunk_max_72_gives_two_chunks():
    a, b = make_a(), make_b()
    rendered = conv_chunker.render([a, b])[0]
    text, chunks = conv_chunker.chunk_conversations([a, b], max_chars=72)
    assert text == rendered
    assert len(chunks) == 2
    expected = [(0, 0, 69), (1, 69, 140)]
    for chunk, (index, start, end) in zip(chunks, expected):
        assert field(chunk, "source_id") == "s"
        assert field(chunk, "index") == index
        assert field(chunk, "start") == start
        assert field(chunk, "end") == end
        assert field(chunk, "text") == text[start:end]
        assert field(chunk, "page") is None


def test_chunk_max_20_ranges():
    text, chunks = conv_chunker.chunk_conversations(
        [make_a(), make_b()], max_chars=20
    )
    assert ranges(chunks) == [(0, 18), (18, 69), (69, 92), (92, 106), (106, 140)]
    for i, chunk in enumerate(chunks):
        assert field(chunk, "index") == i
        assert field(chunk, "source_id") == "s"
        assert field(chunk, "text") == text[field(chunk, "start"):field(chunk, "end")]
        assert field(chunk, "page") is None


def test_chunk_default_max_gives_one_chunk():
    text, chunks = conv_chunker.chunk_conversations([make_a(), make_b()])
    assert text == EXPECTED_TEXT
    assert len(chunks) == 1
    chunk = chunks[0]
    assert field(chunk, "index") == 0
    assert field(chunk, "start") == 0
    assert field(chunk, "end") == len(text)
    assert field(chunk, "text") == text
    assert field(chunk, "source_id") == "s"
    assert field(chunk, "page") is None


def test_chunk_no_conversations():
    result = conv_chunker.chunk_conversations([])
    assert tuple(result) == ("", [])


def test_mixed_source_ids_raise_value_error():
    with pytest.raises(ValueError):
        conv_chunker.chunk_conversations([make_a(), make_b(source_id="other")])


def test_message_at_offsets():
    _text, spans = conv_chunker.render([make_a(), make_b()])
    results = [conv_chunker.message_at(spans, off) for off in (0, 18, 68, 69, 100, 139)]
    assert results == [None, "m1", "m1", "m2", None, "m3"]