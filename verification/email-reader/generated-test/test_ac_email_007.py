# hotdocs-criterion: sha256:b87a94927ea6a6ce6cdfdf9d3612772a36b679e4af1faba8a9dde4735cb2ac89
import email_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def participant_tuple(p):
    return (
        field(p, "participant_id"),
        field(p, "display_name"),
        field(p, "email"),
        field(p, "handle"),
    )


def test_ac_email_007_x_from_display_name_for_sender(tmp_path):
    raw = (
        "Message-ID: <x@y>\r\n"
        "From: louise.kitchen@enron.com\r\n"
        "X-From: Louise Kitchen <IMCEANOTES-x@ENRON>\r\n"
        "To: a@enron.com\r\n"
        "X-To: Golden, Jeff\r\n"
        "Subject: Plan\r\n"
        "\r\n"
        "Hi\r\n"
    )
    path = tmp_path / "x.eml"
    path.write_bytes(raw.encode("utf-8"))

    conversations = email_reader.read_email(str(path), "sources/x.eml")

    assert len(conversations) == 1
    participants = field(conversations[0], "participants")
    got = [participant_tuple(p) for p in participants]

    assert got == [
        ("louise.kitchen@enron.com", "Louise Kitchen", "louise.kitchen@enron.com", None),
        ("a@enron.com", "a@enron.com", "a@enron.com", None),
    ]