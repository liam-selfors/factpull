# hotdocs-criterion: sha256:f7b2c8b46056e2efb55d075651c602cb0f1b338fb5c4270451834501ad9b9d78
import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT_TEXT = (
    "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n"
    "<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n"
    "<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\n"
    "Bo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
)


def _read(tmp_path):
    path = tmp_path / "standup.vtt"
    path.write_bytes(VTT_TEXT.encode("utf-8"))
    return transcript_reader.read_transcript(str(path), "sources/standup.vtt")


def test_conversation_fields(tmp_path):
    conv = _read(tmp_path)
    assert field(conv, "conversation_id") == "sources/standup.vtt"
    assert field(conv, "source_id") == "sources/standup.vtt"
    assert field(conv, "medium") == "meeting"
    assert field(conv, "title") == "standup"
    assert field(conv, "started_at") is None


def test_messages(tmp_path):
    conv = _read(tmp_path)
    messages = list(field(conv, "messages"))
    assert len(messages) == 3
    expected_ids = [
        "sources/standup.vtt#1",
        "sources/standup.vtt#2",
        "sources/standup.vtt#3",
    ]
    expected_locations = ["00:00:01.000", "00:00:07.000", "00:00:10.000"]
    assert [field(m, "message_id") for m in messages] == expected_ids
    assert [field(m, "location") for m in messages] == expected_locations
    for m in messages:
        assert field(m, "conversation_id") == "sources/standup.vtt"
        assert field(m, "sent_at") is None
        assert field(m, "reply_to") is None


def test_participants(tmp_path):
    conv = _read(tmp_path)
    participants = list(field(conv, "participants"))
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
        ("speaker:Ada Lovelace", "Ada Lovelace", None, None),
        ("speaker:Bo", "Bo", None, None),
        ("speaker:unknown", "Unknown speaker", None, None),
    ]


def test_format_offset():
    assert transcript_reader.format_offset(0.0) == "00:00:00.000"
    assert transcript_reader.format_offset(59.9996) == "00:01:00.000"
    assert transcript_reader.format_offset(3723.5) == "01:02:03.500"