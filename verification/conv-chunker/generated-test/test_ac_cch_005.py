# hotdocs-criterion: sha256:424d98c96b8c701e86b1da2bbfe8dced3a5f470022a190b50682a1349abbfe17
import hashlib
from types import SimpleNamespace

import pytest

import conv_chunker


MAX_CHARS = 2000
POSITIONS = (60, 300, 540)
N = 600


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def message_text(i):
    return f"line {i}: " + " ".join(f"word{(i + k) % 40}" for k in range(5 + i % 13))


def make_message(message_id, location, text):
    return SimpleNamespace(
        message_id=message_id,
        sender="p",
        sent_at=None,
        location=location,
        text=text,
    )


def original_messages():
    return [
        make_message(f"m{i}", f"x.json message {i + 1}", message_text(i))
        for i in range(N)
    ]


def make_conversation(messages):
    return SimpleNamespace(
        source_id="s",
        conversation_id="c",
        title="T",
        medium="chat",
        participants=[SimpleNamespace(participant_id="p", display_name="P")],
        messages=messages,
    )


def relocate(messages):
    # Locations number the messages as a reader would, after the edit.
    return [
        make_message(m.message_id, f"x.json message {j + 1}", m.text)
        for j, m in enumerate(messages)
    ]


def edit_add_word(pos):
    msgs = original_messages()
    msgs[pos] = make_message(msgs[pos].message_id, msgs[pos].location, msgs[pos].text + " extraword")
    return make_conversation(msgs)


def edit_insert_after(pos):
    msgs = original_messages()
    msgs.insert(pos + 1, make_message("inserted", "", "an inserted message about something new"))
    return make_conversation(relocate(msgs))


def edit_remove(pos):
    msgs = original_messages()
    del msgs[pos]
    return make_conversation(relocate(msgs))


EDITS = {
    "add_word": edit_add_word,
    "insert_after": edit_insert_after,
    "remove": edit_remove,
}


def sorted_chunks(chunks):
    return sorted(chunks, key=lambda c: field(c, "index"))


def check_structure(text, chunks, max_chars):
    chunks = sorted_chunks(chunks)
    assert [field(c, "index") for c in chunks] == list(range(len(chunks)))
    pos = 0
    for c in chunks:
        start = field(c, "start")
        end = field(c, "end")
        ctext = field(c, "text")
        assert start == pos, "gap or overlap between chunks"
        assert end > start
        assert ctext == text[start:end]
        assert len(ctext) <= max_chars
        assert start == 0 or text[start - 1] == "\n", "chunk does not start at a line start"
        assert field(c, "source_id") == "s"
        pos = end
    assert pos == len(text)


def segments_of(text, max_chars):
    """Segment ranges (start, end) of the text by the interface's layout 2 rule."""
    seg_size = max_chars * 5 // 3
    lines = text.splitlines(keepends=True)
    assert "".join(lines) == text
    segments = []
    seg_start = 0
    offset = 0
    for li, line in enumerate(lines):
        is_header = line.startswith("== ")
        if is_header and li != 0 and offset > seg_start:
            segments.append((seg_start, offset))
            seg_start = offset
        offset += len(line)
        h = int(hashlib.sha256(line.encode("utf-8")).hexdigest()[:8], 16)
        if h * seg_size < len(line) * 2 ** 32:
            segments.append((seg_start, offset))
            seg_start = offset
    if offset > seg_start:
        segments.append((seg_start, offset))
    return segments


@pytest.fixture(scope="module")
def original():
    conv = make_conversation(original_messages())
    text, chunks = conv_chunker.chunk_conversations([conv], max_chars=MAX_CHARS)
    _, spans = conv_chunker.render([conv])
    return text, sorted_chunks(chunks), spans


def test_original_chunks_are_well_formed(original):
    text, chunks, _ = original
    check_structure(text, chunks, MAX_CHARS)
    assert len(chunks) >= 20


@pytest.mark.parametrize("pos", POSITIONS)
@pytest.mark.parametrize("edit", sorted(EDITS))
def test_edit_changes_only_nearby_chunks(original, edit, pos):
    text, chunks, spans = original
    k_texts = {field(c, "text") for c in chunks}

    new_conv = EDITS[edit](pos)
    new_text, new_chunks = conv_chunker.chunk_conversations([new_conv], max_chars=MAX_CHARS)
    new_chunks = sorted_chunks(new_chunks)
    check_structure(new_text, new_chunks, MAX_CHARS)
    new_texts = {field(c, "text") for c in new_chunks}

    # New chunk texts not among K's texts are consecutive chunks.
    changed = [field(c, "index") for c in new_chunks if field(c, "text") not in k_texts]
    if changed:
        assert changed == list(range(changed[0], changed[0] + len(changed))), changed

    # Locate the segment holding the edited message in the original text.
    span = next(s for s in spans if s[0] == f"m{pos}")
    msg_start = span[1]
    segments = segments_of(text, MAX_CHARS)
    seg_i = next(i for i, (s, e) in enumerate(segments) if s <= msg_start < e)
    seg_start = segments[seg_i][0]
    if seg_i + 1 < len(segments):
        next_end = segments[seg_i + 1][1]
    else:
        next_end = len(text)

    for c in chunks:
        if field(c, "end") <= seg_start or field(c, "start") >= next_end:
            assert field(c, "text") in new_texts, (
                "chunk " + repr(field(c, "index")) + " away from the edit changed"
            )


def test_layout1_insert_changes_many_chunks():
    conv = make_conversation(original_messages())
    text, chunks = conv_chunker.chunk_conversations([conv], max_chars=MAX_CHARS, layout=1)
    check_structure(text, chunks, MAX_CHARS)
    old_texts = {field(c, "text") for c in chunks}

    new_conv = edit_insert_after(60)
    new_text, new_chunks = conv_chunker.chunk_conversations([new_conv], max_chars=MAX_CHARS, layout=1)
    check_structure(new_text, new_chunks, MAX_CHARS)
    changed = [c for c in new_chunks if field(c, "text") not in old_texts]
    assert len(changed) >= 10