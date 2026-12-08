# hotdocs-criterion: sha256:44e5cf3070c8d6c15b6879d52950f9f5f591aa4a08d3dca8230301b0842264c5
"""AC-DISC-001: detect_kind maps a file name's last extension, case-insensitively,
to (kind, media_type), and returns None for unknown or missing extensions."""

import pytest

import source_discovery


CASES = [
    ("a/Report.PDF", ("text", "application/pdf")),
    ("b/data.jsonl", ("tree", "application/x-ndjson")),
    ("notes.markdown", ("text", "text/markdown")),
    ("x.tar.csv", ("table", "text/csv")),
    ("README", None),
    ("photo.png", None),
]


@pytest.mark.parametrize("path,expected", CASES)
def test_detect_kind_each_path(path, expected):
    result = source_discovery.detect_kind(path)
    if expected is None:
        assert result is None
    else:
        assert result is not None
        assert tuple(result) == expected


def test_detect_kind_all_paths_respectively():
    results = [source_discovery.detect_kind(p) for p, _ in CASES]
    normalized = [None if r is None else tuple(r) for r in results]
    assert normalized == [e for _, e in CASES]