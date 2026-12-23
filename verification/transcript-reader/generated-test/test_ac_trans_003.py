# hotdocs-criterion: sha256:ce26aa2be6bc8aaabbb8f1cc6a97edc633552ed85701a65862edc0360718d3b5
import transcript_reader


VTT_TEXT = (
    "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n"
    "<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n"
    "<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\n"
    "Bo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
)

SOURCE_ID = "sources/standup.vtt"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _read(tmp_path):
    sources = tmp_path / "sources"
    sources.mkdir()
    path = sources / "standup.vtt"
    path.write_bytes(VTT_TEXT.encode("utf-8"))
    return transcript_reader.read_transcript(str(path), SOURCE_ID, repo_root=str(tmp_path))


def test_conversation_fields(tmp_path):
    conv = _read(tmp_path)
    assert field(conv, "conversation_id") == SOURCE_ID
    assert field(conv, "source_id") == SOURCE_ID
    assert field(conv, "medium") == "meeting"
    assert field(conv, "title") == "standup"
    assert field(conv, "started_at") is None


def test_messages_merged_and_numbered(tmp_path):
    conv = _read(tmp_path)
    messages = list(field(conv, "messages"))
    assert len(messages) == 3

    expected = [
        ("#1", "speaker:Ada Lovelace", "We ship Friday. Bo owns the release notes.",
         1.0, 6.0, "00:00:01.000"),
        ("#2", "speaker:Bo", "OK & I'll send them Thursday.", 7.0, 9.25, "00:00:07.000"),
        ("#3", "speaker:unknown", "(laughter)", 10.0, 11.0, "00:00:10.000"),
    ]
    for msg, (suffix, sender, text, start, end, location) in zip(messages, expected):
        assert field(msg, "message_id") == SOURCE_ID + suffix
        assert field(msg, "conversation_id") == SOURCE_ID
        assert field(msg, "sent_at") is None
        assert field(msg, "reply_to") is None
        assert field(msg, "location") == location
        assert field(msg, "sender") == sender
        assert field(msg, "text") == text
        assert abs(field(msg, "start_seconds") - start) < 1e-9
        assert abs(field(msg, "end_seconds") - end) < 1e-9


def test_participants_in_order(tmp_path):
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