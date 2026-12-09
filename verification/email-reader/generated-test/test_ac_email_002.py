# hotdocs-criterion: sha256:0ba8f18cdb3cebcbfe4fbeea20838d6e65972ff1ac92b4fe26815dddc35f0ba6
import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _mbox_text():
    lines = [
        "From MAILER-DAEMON Sat Mar  1 10:00:00 2025",
        "Message-ID: <m1@x>",
        "From: Ada Lovelace <Ada@Example.com>",
        "To: bo@example.com",
        "Date: Sat, 01 Mar 2025 10:00:00 +0100",
        "Subject: Launch date",
        "",
        "Ship Friday?",
        "",
        "-- ",
        "Ada",
        "",
        "From MAILER-DAEMON Sat Mar  1 10:05:00 2025",
        "Message-ID: <m3@x>",
        "From: cy@example.com",
        "To: ada@example.com",
        "Subject: Other",
        "",
        "Unrelated",
        "",
        "From MAILER-DAEMON Sat Mar  1 09:30:00 2025",
        "Message-ID: <m2@x>",
        "In-Reply-To: <m1@x>",
        "References: <m1@x>",
        "From: Bo <bo@example.com>",
        "To: ada@example.com",
        "Cc: cy@example.com",
        "Date: Sat, 01 Mar 2025 09:30:00 +0000",
        "Subject: RE: Re: Launch date",
        "",
        "Yes.",
        "",
        "On Sat, Ada wrote:",
        "> Ship Friday?",
        "",
    ]
    return "\n".join(lines) + "\n"


def test_ac_email_002_groups_orders_and_fills_conversations(tmp_path, monkeypatch):
    path = tmp_path / "q1.mbox"
    path.write_bytes(_mbox_text().encode("utf-8"))
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    conversations = email_reader.read_email(str(path), "sources/q1.mbox")

    assert len(conversations) == 2
    assert [field(c, "conversation_id") for c in conversations] == ["<m1@x>", "<m3@x>"]

    first, second = conversations

    assert field(first, "source_id") == "sources/q1.mbox"
    assert field(first, "medium") == "email"
    assert field(first, "title") == "Launch date"
    assert field(first, "started_at") == "2025-03-01T09:00:00Z"

    participants = [
        (
            field(p, "participant_id"),
            field(p, "display_name"),
            field(p, "email"),
            field(p, "handle"),
        )
        for p in field(first, "participants")
    ]
    assert participants == [
        ("ada@example.com", "Ada Lovelace", "ada@example.com", None),
        ("bo@example.com", "Bo", "bo@example.com", None),
        ("cy@example.com", "cy@example.com", "cy@example.com", None),
    ]

    assert field(second, "title") == "Other"
    assert field(second, "started_at") is None
    second_messages = field(second, "messages")
    assert len(second_messages) == 1
    assert field(second_messages[0], "sent_at") is None