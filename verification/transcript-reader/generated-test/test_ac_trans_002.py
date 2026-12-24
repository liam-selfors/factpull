# hotdocs-criterion: sha256:7e3b98f2abbf4313f9e4d8f9842b7f1a7f1e14a16448e17641f2e2ca9a10fe26
import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))


def test_ac_trans_002_vtt_speakers_and_cleaning(tmp_path):
    text = (
        "WEBVTT\n\nNOTE exported by Zoom\n\n1\n"
        "00:00:01.000 --> 00:00:04.000 align:start\n"
        "<v Ada Lovelace>We ship Friday.</v>\n\n2\n"
        "00:00:04.500 --> 00:00:06.000\n"
        "<v Ada Lovelace>Bo owns the release notes.\n\n3\n"
        "00:00:07.000 --> 00:00:09.250\n"
        "Bo: OK &amp; I'll send\nthem Thursday.\n\n"
        "00:00:10.000 --> 00:00:11.000\n(laughter)\n"
    )
    path = tmp_path / "standup.vtt"
    _write(path, text)

    conv = transcript_reader.read_transcript(
        str(path), "sources/standup.vtt", repo_root=str(tmp_path)
    )
    messages = list(field(conv, "messages"))

    assert [field(m, "sender") for m in messages] == [
        "speaker:Ada Lovelace",
        "speaker:Bo",
        "speaker:unknown",
    ]
    assert [field(m, "text") for m in messages] == [
        "We ship Friday. Bo owns the release notes.",
        "OK & I'll send them Thursday.",
        "(laughter)",
    ]


def test_ac_trans_002_srt_digit_name_and_empty_cue(tmp_path):
    text = (
        "1\r\n00:00:00,000 --> 00:00:02,000\r\n12: not a name\r\n\r\n"
        "2\r\n00:00:02,000 --> 00:00:03,000\r\n<i></i>\r\n"
    )
    path = tmp_path / "b.srt"
    _write(path, text)

    conv = transcript_reader.read_transcript(
        str(path), "sources/b.srt", repo_root=str(tmp_path)
    )
    messages = list(field(conv, "messages"))

    assert len(messages) == 1
    assert field(messages[0], "sender") == "speaker:unknown"
    assert field(messages[0], "text") == "12: not a name"