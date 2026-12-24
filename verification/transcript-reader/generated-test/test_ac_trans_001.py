# hotdocs-criterion: sha256:b8c102e0aa15ca4800750fdcd2666ac29f84bcccefebc8801ac0c9c1ab10c121
import pytest

import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


STANDUP_TEXT = (
    "WEBVTT\n\nNOTE exported by Zoom\n\n1\n00:00:01.000 --> 00:00:04.000 align:start\n"
    "<v Ada Lovelace>We ship Friday.</v>\n\n2\n00:00:04.500 --> 00:00:06.000\n"
    "<v Ada Lovelace>Bo owns the release notes.\n\n3\n00:00:07.000 --> 00:00:09.250\n"
    "Bo: OK &amp; I'll send\nthem Thursday.\n\n00:00:10.000 --> 00:00:11.000\n(laughter)\n"
)


def test_vtt_cues_merge_into_messages_with_expected_offsets(tmp_path):
    path = tmp_path / "standup.vtt"
    path.write_bytes(STANDUP_TEXT.encode("utf-8"))

    conversation = transcript_reader.read_transcript(
        str(path), "sources/standup.vtt", repo_root=str(tmp_path)
    )

    messages = field(conversation, "messages")
    spans = [
        (field(m, "start_seconds"), field(m, "end_seconds")) for m in messages
    ]
    assert len(spans) == 3
    expected = [(1.0, 6.0), (7.0, 9.25), (10.0, 11.0)]
    for (start, end), (exp_start, exp_end) in zip(spans, expected):
        assert start == pytest.approx(exp_start)
        assert end == pytest.approx(exp_end)


def test_parse_timestamp_accepts_documented_forms():
    assert transcript_reader.parse_timestamp("01:02:03.500") == pytest.approx(3723.5)
    assert transcript_reader.parse_timestamp("02:03.250") == pytest.approx(123.25)
    assert transcript_reader.parse_timestamp("100:00:00,001") == pytest.approx(
        360000.001
    )


def test_parse_timestamp_rejects_other_forms():
    with pytest.raises(transcript_reader.TranscriptReadError):
        transcript_reader.parse_timestamp("1:2")


def test_vtt_without_header_raises_naming_path(tmp_path):
    path = tmp_path / "a.vtt"
    path.write_bytes("00:00:01.000 --> 00:00:02.000\nHi\n".encode("utf-8"))

    with pytest.raises(transcript_reader.TranscriptReadError) as excinfo:
        transcript_reader.read_transcript(
            str(path), "sources/a.vtt", repo_root=str(tmp_path)
        )
    assert "a.vtt" in str(excinfo.value)