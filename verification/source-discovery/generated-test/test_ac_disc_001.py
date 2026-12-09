# hotdocs-criterion: sha256:889c4a081cd05efdd1fdd0a98a996dd6842d8da2f7e9f2cc4474c6e3226282ee
import pytest

import source_discovery


FIRST_CASES = [
    ("a/Report.PDF", ("text", "application/pdf")),
    ("b/data.jsonl", ("tree", "application/x-ndjson")),
    ("notes.markdown", ("text", "text/markdown")),
    ("x.tar.csv", ("table", "text/csv")),
    ("README", None),
    ("photo.png", None),
]

SECOND_CASES = [
    ("mail/Q1.MBOX", ("text", "application/mbox")),
    ("calls/standup.vtt", ("text", "text/vtt")),
    ("calls/b.srt", ("text", "application/x-subrip")),
    ("slack/export.zip", ("tree", "application/zip")),
]


def _check(path, expected):
    result = source_discovery.detect_kind(path)
    if expected is None:
        assert result is None, (path, result)
    else:
        assert result is not None, path
        assert isinstance(result, tuple), (path, result)
        assert result == expected, (path, result)


@pytest.mark.parametrize("path,expected", FIRST_CASES)
def test_detect_kind_first_group(path, expected):
    _check(path, expected)


@pytest.mark.parametrize("path,expected", SECOND_CASES)
def test_detect_kind_conversation_kinds(path, expected):
    _check(path, expected)


def test_detect_kind_respectively_first_group():
    results = [source_discovery.detect_kind(p) for p, _ in FIRST_CASES]
    assert results == [e for _, e in FIRST_CASES]


def test_detect_kind_respectively_second_group():
    results = [source_discovery.detect_kind(p) for p, _ in SECOND_CASES]
    assert results == [e for _, e in SECOND_CASES]