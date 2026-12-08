# hotdocs-criterion: sha256:c2329397e8c33e9bfece953b100293922cf10a1b69b8e3bcd5298dca2345985c
"""AC-DISC-001: detect_kind maps a file name's last extension, case-insensitively,
to (kind, media_type), and returns None for an unknown extension or none at all."""

import source_discovery


CASES = [
    ("a/Report.PDF", ("text", "application/pdf")),
    ("b/data.jsonl", ("tree", "application/x-ndjson")),
    ("notes.markdown", ("text", "text/markdown")),
    ("x.tar.csv", ("table", "text/csv")),
    ("README", None),
    ("photo.png", None),
]


def test_detect_kind_returns_expected_results_respectively():
    results = [source_discovery.detect_kind(path) for path, _ in CASES]
    expected = [want for _, want in CASES]
    normalized = [tuple(r) if r is not None else None for r in results]
    assert normalized == expected


def test_detect_kind_each_path_individually():
    for path, want in CASES:
        got = source_discovery.detect_kind(path)
        if want is None:
            assert got is None, path
        else:
            assert got is not None, path
            assert tuple(got) == want, path
            assert len(tuple(got)) == 2, path