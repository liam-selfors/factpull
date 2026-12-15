# hotdocs-criterion: sha256:c9460d8af216be37a57b2d2c1f1e9bd14f991b130943bfd882e0fa7f440c97f1
import dataclasses

import pytest

import document_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


NOTES_HTML = (
    "<html><head><title> Q1 \n Plan </title></head><body>"
    "<p>Ship on <b>Friday</b>.</p><p>Bo owns it.</p></body></html>"
)


def _write_text(path, text):
    path.write_bytes(text.encode("utf-8"))
    return str(path)


def test_html_document_becomes_one_conversation(tmp_path):
    path = _write_text(tmp_path / "notes.html", NOTES_HTML)
    sid = "sources/notes.html"
    conv = document_reader.read_document(path, sid)

    assert field(conv, "conversation_id") == sid
    assert field(conv, "source_id") == sid
    assert field(conv, "medium") == "document"
    assert field(conv, "title") == "Q1 Plan"
    assert field(conv, "started_at") is None

    participants = field(conv, "participants")
    assert len(participants) == 1
    p = participants[0]
    assert field(p, "participant_id") == "document:" + sid
    assert field(p, "display_name") == "document"
    assert field(p, "email") is None
    assert field(p, "handle") is None

    messages = field(conv, "messages")
    assert len(messages) == 2
    expected = [
        ("sources/notes.html#1", "Ship on Friday.", "paragraph 1"),
        ("sources/notes.html#2", "Bo owns it.", "paragraph 2"),
    ]
    for m, (mid, text, loc) in zip(messages, expected):
        assert field(m, "message_id") == mid
        assert field(m, "conversation_id") == sid
        assert field(m, "sender") == "document:" + sid
        assert field(m, "sent_at") is None
        assert field(m, "start_seconds") is None
        assert field(m, "end_seconds") is None
        assert field(m, "reply_to") is None
        assert field(m, "text") == text
        assert field(m, "location") == loc

    # The participants and messages are conv-records dataclass instances.
    assert type(conv).__name__ == "Conversation"
    assert type(p).__name__ == "Participant"
    assert dataclasses.is_dataclass(p)
    for m in messages:
        assert type(m).__name__ == "Message"
        assert dataclasses.is_dataclass(m)

    # Whole-value equality, built with the same conv-records classes.
    Conversation = type(conv)
    Participant = type(p)
    Message = type(messages[0])
    expected_conv = Conversation(
        conversation_id=sid,
        source_id=sid,
        medium="document",
        title="Q1 Plan",
        started_at=None,
        participants=[
            Participant(
                participant_id="document:" + sid,
                display_name="document",
                email=None,
                handle=None,
            )
        ],
        messages=[
            Message(
                message_id=sid + "#1",
                conversation_id=sid,
                sender="document:" + sid,
                sent_at=None,
                start_seconds=None,
                end_seconds=None,
                reply_to=None,
                text="Ship on Friday.",
                location="paragraph 1",
            ),
            Message(
                message_id=sid + "#2",
                conversation_id=sid,
                sender="document:" + sid,
                sent_at=None,
                start_seconds=None,
                end_seconds=None,
                reply_to=None,
                text="Bo owns it.",
                location="paragraph 2",
            ),
        ],
    )
    assert conv == expected_conv


def test_title_falls_back_to_file_name_and_uppercase_extension(tmp_path):
    path = _write_text(tmp_path / "plain.HTM", "<body><p>x</p></body>")
    conv = document_reader.read_document(path, "plain.HTM")
    assert field(conv, "title") == "plain"
    messages = field(conv, "messages")
    assert len(messages) == 1
    assert field(messages[0], "text") == "x"


def test_collapse():
    assert document_reader.collapse(" a \n\t b ") == "a b"
    assert document_reader.collapse("  ") == ""


def test_unsupported_extension_raises(tmp_path):
    path = _write_text(tmp_path / "a.txt", "hello")
    with pytest.raises(document_reader.DocumentReadError) as exc:
        document_reader.read_document(path, "a.txt")
    assert "a.txt" in str(exc.value)


def test_html_without_blocks_raises(tmp_path):
    path = _write_text(
        tmp_path / "empty.html",
        "<html><body><script>var x = 1;</script><p>   </p></body></html>",
    )
    with pytest.raises(document_reader.DocumentReadError) as exc:
        document_reader.read_document(path, "empty.html")
    assert "empty.html" in str(exc.value)


def test_unparseable_docx_raises(tmp_path):
    p = tmp_path / "bad.docx"
    p.write_bytes(b"not a zip file")
    with pytest.raises(document_reader.DocumentReadError) as exc:
        document_reader.read_document(str(p), "bad.docx")
    assert "bad.docx" in str(exc.value)


def test_missing_file_raises(tmp_path):
    p = tmp_path / "missing.pdf"
    assert not p.exists()
    with pytest.raises(document_reader.DocumentReadError) as exc:
        document_reader.read_document(str(p), "missing.pdf")
    assert "missing.pdf" in str(exc.value)