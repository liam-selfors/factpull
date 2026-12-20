# hotdocs-criterion: sha256:b3494d94d4a36f45bcf3801f121d7784f9fd7f409e4ad4527f98b279b641e5e9
"""AC-DISC-001: detect_kind returns the kind and media type for a path's last extension.

Covers: R-DISC-001
"""

import pytest

import source_discovery


GROUP_ONE = [
    ("a/Report.PDF", ("text", "application/pdf")),
    ("b/data.jsonl", ("tree", "application/x-ndjson")),
    ("notes.markdown", ("text", "text/markdown")),
    ("x.tar.csv", ("table", "text/csv")),
    ("README", None),
    ("photo.png", None),
]

GROUP_TWO = [
    ("mail/Q1.MBOX", ("text", "application/mbox")),
    ("calls/standup.vtt", ("text", "text/vtt")),
    ("calls/b.srt", ("text", "application/x-subrip")),
    ("slack/export.zip", ("tree", "application/zip")),
]

GROUP_THREE = [
    ("rec/Standup.WAV", ("audio", "audio/wav")),
    ("a.mp3", ("audio", "audio/mpeg")),
    ("b.m4a", ("audio", "audio/mp4")),
    ("c.flac", ("audio", "audio/flac")),
    ("d.ogg", ("audio", "audio/ogg")),
    ("e.opus", ("audio", "audio/ogg")),
    ("f.webm", ("audio", "audio/webm")),
    ("g.mp4", None),
]


def check(path, expected):
    result = source_discovery.detect_kind(path)
    if expected is None:
        assert result is None, (
            "detect_kind(" + repr(path) + ") returned " + repr(result) + ", expected None"
        )
    else:
        assert result is not None, (
            "detect_kind(" + repr(path) + ") returned None, expected " + repr(expected)
        )
        assert len(result) == 2
        assert tuple(result) == expected, (
            "detect_kind(" + repr(path) + ") returned " + repr(result) + ", expected " + repr(expected)
        )


@pytest.mark.parametrize("path, expected", GROUP_ONE)
def test_detect_kind_documents_tables_and_unknowns(path, expected):
    check(path, expected)


@pytest.mark.parametrize("path, expected", GROUP_TWO)
def test_detect_kind_mail_captions_and_archives(path, expected):
    check(path, expected)


@pytest.mark.parametrize("path, expected", GROUP_THREE)
def test_detect_kind_audio(path, expected):
    check(path, expected)


def test_detect_kind_all_paths_in_order():
    cases = GROUP_ONE + GROUP_TWO + GROUP_THREE
    results = []
    for path, _expected in cases:
        result = source_discovery.detect_kind(path)
        results.append(None if result is None else tuple(result))
    assert results == [expected for _path, expected in cases]