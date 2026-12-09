# hotdocs-criterion: sha256:55d3cd5c88fafba78f6d4b9086348e5faf6636d37cf0f9b12d1d092af2605625
"""AC-EMAIL-007: participants take the sender's display name from a cleaned X-From
header when From carries none, and fall back to the address for recipients."""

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


def test_ac_email_007_participants_from_x_from(tmp_path):
    eml = (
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
    path.write_bytes(eml.encode("utf-8"))

    # An empty repo_root has no gen/ directory, so conv-records is loaded
    # from the tool's own copy.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    conversations = email_reader.read_email(
        str(path), "sources/x.eml", repo_root=str(repo_root)
    )

    assert len(conversations) == 1
    participants = field(conversations[0], "participants")
    got = [participant_tuple(p) for p in participants]

    assert got == [
        (
            "louise.kitchen@enron.com",
            "Louise Kitchen",
            "louise.kitchen@enron.com",
            None,
        ),
        ("a@enron.com", "a@enron.com", "a@enron.com", None),
    ]