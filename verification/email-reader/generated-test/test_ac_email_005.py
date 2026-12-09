# hotdocs-criterion: sha256:79feb93debe5b6543fb66e9fea74ce5a3241114f897192a1cf4cea54fb789c09
import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _message(message_id, sender, date, subject, body):
    lines = ["From MAILER-DAEMON Thu Jan  1 00:00:00 1970"]
    lines.append("Message-ID: " + message_id)
    lines.append("From: " + sender)
    lines.append("Date: " + date)
    if subject is not None:
        lines.append("Subject: " + subject)
    lines.append("MIME-Version: 1.0")
    lines.append("Content-Type: text/plain; charset=utf-8")
    lines.append("")
    return "\n".join(lines) + "\n" + body + "\n\n"


def _write_mbox(path):
    r1_body = (
        "Prepare an action plan.\n\n\n\n"
        "Orlando Gonzalez\n"
        "05/25/2001 04:52 AM\n"
        "To:\tRemi Collonges\n"
        "cc:\tJoe\n"
        "Subject:\tmae measures\n\n"
        "Old text"
    )
    content = (
        _message("<r1@x>", "remi@example.com",
                 "Fri, 25 May 2001 06:19:51 -0700", "Re: MAE measures", r1_body)
        + _message("<o1@x>", "orlando@example.com",
                   "Fri, 25 May 2001 04:52:25 -0700", "mae  measures",
                   "Can you review?")
        + _message("<n1@x>", "cy@example.com",
                   "Sat, 26 May 2001 09:00:00 -0700", "", "No subject")
        + _message("<n2@x>", "cy@example.com",
                   "Sat, 26 May 2001 10:00:00 -0700", None, "None either")
    )
    path.write_bytes(content.encode("utf-8"))


def test_ac_email_005_subject_threading_and_notes_header(tmp_path):
    mbox_path = tmp_path / "brazil.mbox"
    _write_mbox(mbox_path)

    conversations = email_reader.read_email(str(mbox_path), "sources/brazil.mbox")

    assert len(conversations) == 3
    ids = [field(c, "conversation_id") for c in conversations]
    assert ids == ["<o1@x>", "<n1@x>", "<n2@x>"]

    first = conversations[0]
    assert field(first, "title") == "MAE measures"

    messages = field(first, "messages")
    assert [field(m, "message_id") for m in messages] == ["<o1@x>", "<r1@x>"]
    for m in messages:
        assert field(m, "conversation_id") == "<o1@x>"
        assert field(m, "reply_to") is None

    r1 = messages[1]
    assert field(r1, "text") == "Prepare an action plan."