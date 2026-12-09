# hotdocs-criterion: sha256:511e5c6006f02c869961736fe25de1d275172bd260185eaea271ac3d743b7f43
import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_mbox():
    lines = [
        "From ada@example.com Sat Mar  1 09:00:00 2025",
        "Message-ID: <m1@x>",
        "From: Ada Lovelace <Ada@Example.com>",
        "To: bo@example.com",
        "Date: Sat, 01 Mar 2025 10:00:00 +0100",
        "Subject: Launch date",
        "Content-Type: text/plain; charset=utf-8",
        "",
        "Ship Friday?",
        "",
        "-- ",
        "Ada",
        "",
        "From cy@example.com Sat Mar  1 09:10:00 2025",
        "Message-ID: <m3@x>",
        "From: cy@example.com",
        "To: ada@example.com",
        "Subject: Other",
        "Content-Type: text/plain; charset=utf-8",
        "",
        "Unrelated",
        "",
        "From bo@example.com Sat Mar  1 09:30:00 2025",
        "Message-ID: <m2@x>",
        "In-Reply-To: <m1@x>",
        "References: <m1@x>",
        "From: Bo <bo@example.com>",
        "To: ada@example.com",
        "Cc: cy@example.com",
        "Date: Sat, 01 Mar 2025 09:30:00 +0000",
        "Subject: RE: Re: Launch date",
        "Content-Type: text/plain; charset=utf-8",
        "",
        "Yes.",
        "",
        "On Sat, Ada wrote:",
        "> Ship Friday?",
        "",
    ]
    return "\n".join(lines)


def participant_tuple(p):
    return (
        field(p, "participant_id"),
        field(p, "display_name"),
        field(p, "email"),
        field(p, "handle"),
    )


def test_ac_email_002_groups_orders_and_fills_conversations(tmp_path):
    path = tmp_path / "q1.mbox"
    path.write_bytes(build_mbox().encode("utf-8"))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    conversations = email_reader.read_email(
        str(path), "sources/q1.mbox", repo_root=str(repo_root)
    )

    assert len(conversations) == 2
    first, second = conversations
    assert field(first, "conversation_id") == "<m1@x>"
    assert field(second, "conversation_id") == "<m3@x>"

    assert field(first, "source_id") == "sources/q1.mbox"
    assert field(first, "medium") == "email"
    assert field(first, "title") == "Launch date"
    assert field(first, "started_at") == "2025-03-01T09:00:00Z"
    assert [participant_tuple(p) for p in field(first, "participants")] == [
        ("ada@example.com", "Ada Lovelace", "ada@example.com", None),
        ("bo@example.com", "Bo", "bo@example.com", None),
        ("cy@example.com", "cy@example.com", "cy@example.com", None),
    ]

    assert field(second, "title") == "Other"
    assert field(second, "started_at") is None
    second_messages = field(second, "messages")
    assert len(second_messages) == 1
    assert field(second_messages[0], "sent_at") is None