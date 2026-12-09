# hotdocs-criterion: sha256:a4a910743a9f470956f56dac229b1ffd92794fdec1ff946342c7cba32ffba119
import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_mbox():
    msg1 = (
        "From MAILER-DAEMON Mon Jan  1 00:00:00 2001\n"
        + "Message-ID: <a@y>\n"
        + "From: louise.kitchen@enron.com\n"
        + "To: z@enron.com\n"
        + "X-From: Kitchen, Louise </O=ENRON/CN=LKITCHEN>\n"
        + "Content-Type: text/plain; charset=us-ascii\n"
        + "\n"
        + "One\n"
        + "\n"
    )
    msg2 = (
        "From MAILER-DAEMON Mon Jan  1 00:00:00 2001\n"
        + "Message-ID: <b@y>\n"
        + "From: thomas.meyers@enron.com\n"
        + "To: z@enron.com\n"
        + "X-From: \"Thomas Meyers\" @ENRON\n"
        + "Content-Type: text/plain; charset=us-ascii\n"
        + "\n"
        + "Two\n"
        + "\n"
    )
    return msg1 + msg2


def test_ac_email_008_xfrom_display_names_and_no_subject(tmp_path):
    path = tmp_path / "y.mbox"
    path.write_bytes(build_mbox().encode("ascii"))

    conversations = email_reader.read_email(str(path), "sources/y.mbox")

    assert len(conversations) == 2
    ids = [field(c, "conversation_id") for c in conversations]
    assert ids == ["<a@y>", "<b@y>"]

    for c in conversations:
        assert field(c, "title") is None

    first_participants = field(conversations[0], "participants")
    second_participants = field(conversations[1], "participants")
    assert len(first_participants) >= 1
    assert len(second_participants) >= 1

    p1 = first_participants[0]
    p2 = second_participants[0]
    assert field(p1, "participant_id") == "louise.kitchen@enron.com"
    assert field(p1, "display_name") == "Louise Kitchen"
    assert field(p2, "participant_id") == "thomas.meyers@enron.com"
    assert field(p2, "display_name") == "Thomas Meyers"