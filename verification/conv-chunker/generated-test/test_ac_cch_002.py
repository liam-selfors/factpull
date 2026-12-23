# hotdocs-criterion: sha256:4ef48212a2efe76dae60fc6bbceb4f0def99c955edb348f7f801d92ea149b00b
"""AC-CCH-002: chunk_conversations cuts the layout-1 text exactly as the
interface states, and message_at maps offsets to message ids."""

from types import SimpleNamespace

import pytest

import conv_chunker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def conv_a():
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


def conv_b():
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


def ranges(chunks):
    return [(field(c, "start"), field(c, "end")) for c in chunks]


def test_max_chars_72_gives_two_chunks():
    expected_text = conv_chunker.render([conv_a(), conv_b()], layout=1)[0]
    text, chunks = conv_chunker.chunk_conversations(
        [conv_a(), conv_b()], max_chars=72, layout=1
    )
    assert text == expected_text
    assert len(chunks) == 2
    expected = [(0, 0, 69), (1, 69, 140)]
    for chunk, (index, start, end) in zip(chunks, expected):
        assert field(chunk, "source_id") == "s"
        assert field(chunk, "index") == index
        assert field(chunk, "start") == start
        assert field(chunk, "end") == end
        assert field(chunk, "text") == text[start:end]
        assert field(chunk, "page") is None


def test_max_chars_20_ranges():
    text, chunks = conv_chunker.chunk_conversations(
        [conv_a(), conv_b()], max_chars=20, layout=1
    )
    assert ranges(chunks) == [(0, 18), (18, 69), (69, 92), (92, 106), (106, 140)]
    assert [field(c, "index") for c in chunks] == [0, 1, 2, 3, 4]
    for c in chunks:
        assert field(c, "text") == text[field(c, "start"):field(c, "end")]


def test_default_max_chars_one_chunk():
    text, chunks = conv_chunker.chunk_conversations([conv_a(), conv_b()], layout=1)
    assert text == conv_chunker.render([conv_a(), conv_b()], layout=1)[0]
    assert len(chunks) == 1
    assert field(chunks[0], "index") == 0
    assert field(chunks[0], "start") == 0
    assert field(chunks[0], "end") == len(text)
    assert field(chunks[0], "text") == text
    assert field(chunks[0], "page") is None


def test_no_conversations():
    text, chunks = conv_chunker.chunk_conversations([])
    assert text == ""
    assert list(chunks) == []


def test_mixed_source_ids_raise():
    other = conv_b()
    other.source_id = "other"
    with pytest.raises(ValueError):
        conv_chunker.chunk_conversations([conv_a(), other])


def test_message_at_offsets():
    spans = conv_chunker.render([conv_a(), conv_b()], layout=1)[1]
    got = [conv_chunker.message_at(spans, o) for o in (0, 18, 68, 69, 100, 139)]
    assert got == [None, "m1", "m1", "m2", None, "m3"]