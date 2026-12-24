# hotdocs-criterion: sha256:aa938031ad70378dd3b3ee674279ca18a6052a84d1714ad5a9c3e06707ea0b75
import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT_TEXT = (
    "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n"
    "<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n"
    "<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\n"
    "Bo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
)

SRT_TEXT = (
    "1\r\n00:00:00,000 --> 00:00:02,000\r\n12: not a name\r\n\r\n"
    "2\r\n00:00:02,000 --> 00:00:03,000\r\n<i></i>\r\n"
)


def test_vtt_speakers_and_cleaned_text(tmp_path):
    path = tmp_path / "standup.vtt"
    path.write_bytes(VTT_TEXT.encode("utf-8"))

    conversation = transcript_reader.read_transcript(str(path), "sources/standup.vtt")
    messages = list(field(conversation, "messages"))

    senders = [field(m, "sender") for m in messages]
    texts = [field(m, "text") for m in messages]

    assert senders == ["speaker:Ada Lovelace", "speaker:Bo", "speaker:unknown"]
    assert texts == [
        "We ship Friday. Bo owns the release notes.",
        "OK & I'll send them Thursday.",
        "(laughter)",
    ]


def test_srt_digit_name_is_not_a_speaker_and_empty_cue_skipped(tmp_path):
    path = tmp_path / "b.srt"
    path.write_bytes(SRT_TEXT.encode("utf-8"))

    conversation = transcript_reader.read_transcript(str(path), "sources/b.srt")
    messages = list(field(conversation, "messages"))

    assert len(messages) == 1
    assert field(messages[0], "sender") == "speaker:unknown"
    assert field(messages[0], "text") == "12: not a name"