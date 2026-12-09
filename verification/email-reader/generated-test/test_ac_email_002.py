# hotdocs-criterion: sha256:ad800647cbd97b7f03a25c2851b52263188f05cf408de0c58037f431434e7985
"""AC-EMAIL-002: read_email groups an mbox's messages into conversations by
thread root, orders them by first appearance and fills their fields."""

import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _mbox_text():
    msg1 = (
        "From MAILER-DAEMON Sat Mar  1 10:00:00 2025\n"
        "Message-ID: <m1@x>\n"
        "From: Ada Lovelace <Ada@Example.com>\n"
        "To: bo@example.com\n"
        "Date: Sat, 01 Mar 2025 10:00:00 +0100\n"
        "Subject: Launch date\n"
        "\n"
        "Ship Friday?\n"
        "\n"
        "-- \n"
        "Ada\n"
        "\n"
    )
    msg2 = (
        "From MAILER-DAEMON Sat Mar  1 10:05:00 2025\n"
        "Message-ID: <m3@x>\n"
        "From: cy@example.com\n"
        "To: ada@example.com\n"
        "Subject: Other\n"
        "\n"
        "Unrelated\n"
        "\n"
    )
    msg3 = (
        "From MAILER-DAEMON Sat Mar  1 09:30:00 2025\n"
        "Message-ID: <m2@x>\n"
        "In-Reply-To: <m1@x>\n"
        "References: <m1@x>\n"
        "From: Bo <bo@example.com>\n"
        "To: ada@example.com\n"
        "Cc: cy@example.com\n"
        "Date: Sat, 01 Mar 2025 09:30:00 +0000\n"
        "Subject: RE: Re: Launch date\n"
        "\n"
        "Yes.\n"
        "\n"
        "On Sat, Ada wrote:\n"
        "> Ship Friday?\n"
        "\n"
    )
    return msg1 + msg2 + msg3


def test_ac_email_002_mbox_grouped_into_conversations(tmp_path):
    path = tmp_path / "q1.mbox"
    path.write_bytes(_mbox_text().encode("utf-8"))

    conversations = email_reader.read_email(
        str(path), "sources/q1.mbox", repo_root=str(tmp_path)
    )

    assert len(conversations) == 2
    first, second = conversations
    assert field(first, "conversation_id") == "<m1@x>"
    assert field(second, "conversation_id") == "<m3@x>"

    # First conversation
    assert field(first, "source_id") == "sources/q1.mbox"
    assert field(first, "medium") == "email"
    assert field(first, "title") == "Launch date"
    assert field(first, "started_at") == "2025-03-01T09:00:00Z"

    participants = field(first, "participants")
    got = [
        (
            field(p, "participant_id"),
            field(p, "display_name"),
            field(p, "email"),
            field(p, "handle"),
        )
        for p in participants
    ]
    assert got == [
        ("ada@example.com", "Ada Lovelace", "ada@example.com", None),
        ("bo@example.com", "Bo", "bo@example.com", None),
        ("cy@example.com", "cy@example.com", "cy@example.com", None),
    ]

    # Second conversation
    assert field(second, "title") == "Other"
    assert field(second, "started_at") is None
    second_messages = field(second, "messages")
    assert len(second_messages) == 1
    assert field(second_messages[0], "sent_at") is None