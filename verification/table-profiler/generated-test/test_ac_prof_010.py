# hotdocs-criterion: sha256:cf20f51a13b41ba80568be773ae3e7f41de492e8c6571fb911f429ff7894e247
"""AC-PROF-010: normalize_name shortens names longer than 63 characters
and leaves names of exactly 63 characters unchanged (R-PROF-001)."""

import table_profiler


def test_long_name_is_shortened_to_63_characters():
    result = table_profiler.normalize_name("A" * 70, 1)
    expected = "a" * 54 + "_6bd5e503"
    assert result == expected
    assert len(result) == 63


def test_name_of_exactly_63_characters_is_unchanged():
    result = table_profiler.normalize_name("b" * 63, 1)
    assert result == "b" * 63
    assert len(result) == 63