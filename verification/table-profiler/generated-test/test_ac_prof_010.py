# hotdocs-criterion: sha256:416622c5ea01d423d115faf4a2c7f958bc1803493e42b4eaad1e4cfc11209c0c
"""AC-PROF-010: normalize_name truncates names longer than 63 characters
to 54 characters, `_`, and 8 hex characters of SHA-256, and leaves
63-character names unchanged."""

import table_profiler


def test_long_name_is_truncated_with_hash_suffix():
    result = table_profiler.normalize_name("A" * 70, 1)
    assert result == "a" * 54 + "_6bd5e503"
    assert len(result) == 63


def test_name_of_exactly_63_characters_is_unchanged():
    result = table_profiler.normalize_name("b" * 63, 1)
    assert result == "b" * 63
    assert len(result) == 63