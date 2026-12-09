# hotdocs-criterion: sha256:c1a70e18d77febe26f97ed98f768bc27d7e08dd591284e06659333250073548e
"""AC-EMAIL-005: messages without threading headers are grouped by subject key."""

import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _mbox_message(from_line, headers, body):
    lines = [from_line]
    for name, value in headers:
        if value == "":
            lines.append(name + ":")
        else:
            lines.append(name + ": " + value)
    lines.append("")
    text = "\n".join(lines) + "\n" + body + "\n\n"
    return text


def test_subject_threading_groups_and_orders_conversations(tmp_path):
    r1_body = (
        "Prepare an action plan.\n\n\n\n"
        "Orlando Gonzalez\n"
        "05/25/2001 04:52 AM\n"
        "To:\tRemi Collonges\n"
        "cc:\tJoe\n"
        "Subject:\tmae measures\n"
        "\n"
        "Old text"
    )
    content = ""
    content += _mbox_message(
        "From remi@example.com Fri May 25 13:19:51 2001",
        [
            ("Message-ID", "<r1@x>"),
            ("From", "remi@example.com"),
            ("Date", "Fri, 25 May 2001 06:19:51 -0700"),
            ("Subject", "Re: MAE measures"),
        ],
        r1_body,
    )
    content += _mbox_message(
        "From orlando@example.com Fri May 25 11:52:25 2001",
        [
            ("Message-ID", "<o1@x>"),
            ("From", "orlando@example.com"),
            ("Date", "Fri, 25 May 2001 04:52:25 -0700"),
            ("Subject", "mae  measures"),
        ],
        "Can you review?",
    )
    content += _mbox_message(
        "From cy@example.com Sat May 26 16:00:00 2001",
        [
            ("Message-ID", "<n1@x>"),
            ("From", "cy@example.com"),
            ("Date", "Sat, 26 May 2001 09:00:00 -0700"),
            ("Subject", ""),
        ],
        "No subject",
    )
    content += _mbox_message(
        "From cy@example.com Sat May 26 17:00:00 2001",
        [
            ("Message-ID", "<n2@x>"),
            ("From", "cy@example.com"),
            ("Date", "Sat, 26 May 2001 10:00:00 -0700"),
        ],
        "None either",
    )

    path = tmp_path / "brazil.mbox"
    path.write_bytes(content.encode("utf-8"))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    conversations = email_reader.read_email(
        str(path), "sources/brazil.mbox", repo_root=str(repo_root)
    )

    assert len(conversations) == 3
    assert [field(c, "conversation_id") for c in conversations] == [
        "<o1@x>",
        "<n1@x>",
        "<n2@x>",
    ]

    first = conversations[0]
    assert field(first, "title") == "MAE measures"

    messages = field(first, "messages")
    assert [field(m, "message_id") for m in messages] == ["<o1@x>", "<r1@x>"]
    for m in messages:
        assert field(m, "conversation_id") == "<o1@x>"
        assert field(m, "reply_to") is None

    r1 = messages[1]
    assert field(r1, "text") == "Prepare an action plan."