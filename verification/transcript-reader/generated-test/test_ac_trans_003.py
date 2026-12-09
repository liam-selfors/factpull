# hotdocs-criterion: sha256:bcb33466d02a59f09aea16f807a8e108e75f8365f4b0b3395a3b1a4162e8c51c
from pathlib import Path

import transcript_reader


SOURCE_ID = "sources/standup.vtt"

VTT_TEXT = (
    "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n"
    "<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n"
    "<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\n"
    "Bo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(
        p for p in Path(transcript_reader.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _read(tmp_path):
    path = tmp_path / "standup.vtt"
    path.write_bytes(VTT_TEXT.encode("utf-8"))
    return transcript_reader.read_transcript(
        str(path), SOURCE_ID, repo_root=str(_tool_root())
    )


def test_conversation_fields(tmp_path):
    conv = _read(tmp_path)
    assert field(conv, "conversation_id") == SOURCE_ID
    assert field(conv, "source_id") == SOURCE_ID
    assert field(conv, "medium") == "meeting"
    assert field(conv, "title") == "standup"
    assert field(conv, "started_at") is None


def test_messages(tmp_path):
    conv = _read(tmp_path)
    messages = list(field(conv, "messages"))
    assert len(messages) == 3
    expected_locations = ["00:00:01.000", "00:00:07.000", "00:00:10.000"]
    for n, (msg, loc) in enumerate(zip(messages, expected_locations), start=1):
        assert field(msg, "message_id") == SOURCE_ID + "#" + str(n)
        assert field(msg, "conversation_id") == SOURCE_ID
        assert field(msg, "sent_at") is None
        assert field(msg, "reply_to") is None
        assert field(msg, "location") == loc


def test_participants(tmp_path):
    conv = _read(tmp_path)
    participants = list(field(conv, "participants"))
    expected = [
        ("speaker:Ada Lovelace", "Ada Lovelace", None, None),
        ("speaker:Bo", "Bo", None, None),
        ("speaker:unknown", "Unknown speaker", None, None),
    ]
    actual = [
        (
            field(p, "participant_id"),
            field(p, "display_name"),
            field(p, "email"),
            field(p, "handle"),
        )
        for p in participants
    ]
    assert actual == expected


def test_format_offset():
    assert transcript_reader.format_offset(0.0) == "00:00:00.000"
    assert transcript_reader.format_offset(59.9996) == "00:01:00.000"
    assert transcript_reader.format_offset(3723.5) == "01:02:03.500"