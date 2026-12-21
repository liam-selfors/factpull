# hotdocs-criterion: sha256:b4fcb554cb9b459e51de81bc133c161d81c023de823a6a797be82552b625d810
"""AC-PROF-010: normalize_name shortens names longer than 63 characters
and leaves names of exactly 63 characters unchanged (R-PROF-001)."""

import table_profiler


def test_long_name_is_shortened_with_hash_suffix():
    result = table_profiler.normalize_name("A" * 70, 1)
    expected = "a" * 54 + "_6bd5e503"
    assert result == expected
    assert len(result) == 63


def test_name_of_exactly_63_characters_is_unchanged():
    result = table_profiler.normalize_name("b" * 63, 1)
    assert result == "b" * 63
    assert len(result) == 63