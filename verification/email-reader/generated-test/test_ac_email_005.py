# hotdocs-criterion: sha256:b605df6ba374a51c51d201e49c86ce73e3c47ccc9655d2799ed7c711c1ff5ba9
import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _msg(headers, body):
    out = "From MAILER-DAEMON Thu Jan  1 00:00:00 2001\n"
    for line in headers:
        out += line + "\n"
    out += "\n"
    out += body + "\n"
    out += "\n"
    return out


def test_ac_email_005_subject_threading(tmp_path):
    body1 = (
        "Prepare an action plan.\n\n\n\nOrlando Gonzalez\n05/25/2001 04:52 AM\n"
        "To:\tRemi Collonges\ncc:\tJoe\nSubject:\tmae measures\n\nOld text"
    )
    content = ""
    content += _msg(
        [
            "Message-ID: <r1@x>",
            "From: remi@example.com",
            "Date: Fri, 25 May 2001 06:19:51 -0700",
            "Subject: Re: MAE measures",
        ],
        body1,
    )
    content += _msg(
        [
            "Message-ID: <o1@x>",
            "From: orlando@example.com",
            "Date: Fri, 25 May 2001 04:52:25 -0700",
            "Subject: mae  measures",
        ],
        "Can you review?",
    )
    content += _msg(
        [
            "Message-ID: <n1@x>",
            "From: cy@example.com",
            "Date: Sat, 26 May 2001 09:00:00 -0700",
            "Subject: ",
        ],
        "No subject",
    )
    content += _msg(
        [
            "Message-ID: <n2@x>",
            "From: cy@example.com",
            "Date: Sat, 26 May 2001 10:00:00 -0700",
        ],
        "None either",
    )
    path = tmp_path / "brazil.mbox"
    path.write_bytes(content.encode("utf-8"))

    convs = email_reader.read_email(str(path), "sources/brazil.mbox")

    assert len(convs) == 3
    assert [field(c, "conversation_id") for c in convs] == ["<o1@x>", "<n1@x>", "<n2@x>"]

    first = convs[0]
    assert field(first, "title") == "MAE measures"
    msgs = field(first, "messages")
    assert [field(m, "message_id") for m in msgs] == ["<o1@x>", "<r1@x>"]
    for m in msgs:
        assert field(m, "conversation_id") == "<o1@x>"
        assert field(m, "reply_to") is None
    r1 = msgs[1]
    assert field(r1, "text") == "Prepare an action plan."