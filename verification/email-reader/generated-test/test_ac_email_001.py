# hotdocs-criterion: sha256:5d99ae4cdf9f7b398b18ef88cf980e2ecbe878309fb53ad558c1404528cb962f
import pytest

import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MBOX_TEXT = (
    "From MAILER-DAEMON Sat Mar  1 10:00:00 2025\n"
    "Message-ID: <m1@x>\n"
    "From: Ada Lovelace <Ada@Example.com>\n"
    "To: bo@example.com\n"
    "Date: Sat, 01 Mar 2025 10:00:00 +0100\n"
    "Subject: Launch date\n"
    "MIME-Version: 1.0\n"
    "Content-Type: text/plain; charset=utf-8\n"
    "\n"
    "Ship Friday?\n"
    "\n"
    "-- \n"
    "Ada\n"
    "\n"
    "From MAILER-DAEMON Sat Mar  1 10:05:00 2025\n"
    "Message-ID: <m3@x>\n"
    "From: cy@example.com\n"
    "To: ada@example.com\n"
    "Subject: Other\n"
    "MIME-Version: 1.0\n"
    "Content-Type: text/plain; charset=utf-8\n"
    "\n"
    "Unrelated\n"
    "\n"
    "From MAILER-DAEMON Sat Mar  1 09:30:00 2025\n"
    "Message-ID: <m2@x>\n"
    "In-Reply-To: <m1@x>\n"
    "References: <m1@x>\n"
    "From: Bo <bo@example.com>\n"
    "To: ada@example.com\n"
    "Cc: cy@example.com\n"
    "Date: Sat, 01 Mar 2025 09:30:00 +0000\n"
    "Subject: RE: Re: Launch date\n"
    "MIME-Version: 1.0\n"
    "Content-Type: text/plain; charset=utf-8\n"
    "\n"
    "Yes.\n"
    "\n"
    "On Sat, Ada wrote:\n"
    "> Ship Friday?\n"
)


EXPECTED = [
    {
        "message_id": "<m1@x>",
        "conversation_id": "<m1@x>",
        "sender": "ada@example.com",
        "sent_at": "2025-03-01T09:00:00Z",
        "start_seconds": None,
        "end_seconds": None,
        "reply_to": None,
        "text": "Ship Friday?",
        "location": "message 1",
    },
    {
        "message_id": "<m2@x>",
        "conversation_id": "<m1@x>",
        "sender": "bo@example.com",
        "sent_at": "2025-03-01T09:30:00Z",
        "start_seconds": None,
        "end_seconds": None,
        "reply_to": "<m1@x>",
        "text": "Yes.",
        "location": "message 3",
    },
]


def test_mbox_first_conversation_messages(tmp_path):
    path = tmp_path / "q1.mbox"
    path.write_bytes(MBOX_TEXT.encode("utf-8"))

    conversations = email_reader.read_email(str(path), "sources/q1.mbox")

    assert len(conversations) >= 1
    first = conversations[0]
    messages = list(field(first, "messages"))
    assert len(messages) == len(EXPECTED)
    for actual, expected in zip(messages, EXPECTED):
        for name, value in expected.items():
            assert field(actual, name) == value, (name, field(actual, name), value)


def test_other_extension_raises_naming_path(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("Just some notes.\n", encoding="utf-8")

    with pytest.raises(email_reader.EmailReadError) as excinfo:
        email_reader.read_email(str(path), "sources/notes.txt")

    assert "notes.txt" in str(excinfo.value)