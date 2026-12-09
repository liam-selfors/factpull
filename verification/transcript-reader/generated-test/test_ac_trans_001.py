# hotdocs-criterion: sha256:4439f8d3e508c82f30cb55c31cf0543f3591524dbcd73eedbf4d0efdb29efcb1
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


def test_read_transcript_vtt_message_timings(tmp_path):
    sources = tmp_path / "sources"
    sources.mkdir()
    path = sources / "standup.vtt"
    path.write_bytes(STANDUP_TEXT.encode("utf-8"))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    conv = transcript_reader.read_transcript(
        str(path), "sources/standup.vtt", repo_root=str(repo_root)
    )
    messages = field(conv, "messages")
    timings = [
        (field(m, "start_seconds"), field(m, "end_seconds")) for m in messages
    ]
    assert len(timings) == 3
    expected = [(1.0, 6.0), (7.0, 9.25), (10.0, 11.0)]
    for got, want in zip(timings, expected):
        assert got[0] == pytest.approx(want[0])
        assert got[1] == pytest.approx(want[1])


def test_parse_timestamp_accepts_valid_forms():
    assert transcript_reader.parse_timestamp("01:02:03.500") == pytest.approx(3723.5)
    assert transcript_reader.parse_timestamp("02:03.250") == pytest.approx(123.25)
    assert transcript_reader.parse_timestamp("100:00:00,001") == pytest.approx(
        360000.001
    )


def test_parse_timestamp_rejects_invalid_form():
    with pytest.raises(transcript_reader.TranscriptReadError):
        transcript_reader.parse_timestamp("1:2")


def test_vtt_without_header_raises_naming_path(tmp_path):
    path = tmp_path / "a.vtt"
    path.write_bytes("00:00:01.000 --> 00:00:02.000\nHi\n".encode("utf-8"))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    with pytest.raises(transcript_reader.TranscriptReadError) as excinfo:
        transcript_reader.read_transcript(str(path), "a.vtt", repo_root=str(repo_root))
    assert "a.vtt" in str(excinfo.value)