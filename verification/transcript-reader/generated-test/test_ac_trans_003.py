# hotdocs-criterion: sha256:8e845e57449013fffa1c40728cf0ea6301ab4d3436a05470ee5c81981fde579b
import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT_TEXT = (
    "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n"
    "<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n"
    "<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\n"
    "Bo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
)


def test_read_transcript_fills_conversation_messages_and_participants(tmp_path):
    path = tmp_path / "standup.vtt"
    path.write_bytes(VTT_TEXT.encode("utf-8"))

    conv = transcript_reader.read_transcript(str(path), "sources/standup.vtt")

    assert field(conv, "conversation_id") == "sources/standup.vtt"
    assert field(conv, "source_id") == "sources/standup.vtt"
    assert field(conv, "medium") == "meeting"
    assert field(conv, "title") == "standup"
    assert field(conv, "started_at") is None

    messages = list(field(conv, "messages"))
    assert len(messages) == 3
    expected_ids = [
        "sources/standup.vtt#1",
        "sources/standup.vtt#2",
        "sources/standup.vtt#3",
    ]
    expected_locations = ["00:00:01.000", "00:00:07.000", "00:00:10.000"]
    for msg, mid, loc in zip(messages, expected_ids, expected_locations):
        assert field(msg, "message_id") == mid
        assert field(msg, "conversation_id") == "sources/standup.vtt"
        assert field(msg, "sent_at") is None
        assert field(msg, "reply_to") is None
        assert field(msg, "location") == loc

    participants = list(field(conv, "participants"))
    expected_participants = [
        ("speaker:Ada Lovelace", "Ada Lovelace", None, None),
        ("speaker:Bo", "Bo", None, None),
        ("speaker:unknown", "Unknown speaker", None, None),
    ]
    actual_participants = [
        (
            field(p, "participant_id"),
            field(p, "display_name"),
            field(p, "email"),
            field(p, "handle"),
        )
        for p in participants
    ]
    assert actual_participants == expected_participants


def test_format_offset_examples():
    assert transcript_reader.format_offset(0.0) == "00:00:00.000"
    assert transcript_reader.format_offset(59.9996) == "00:01:00.000"
    assert transcript_reader.format_offset(3723.5) == "01:02:03.500"