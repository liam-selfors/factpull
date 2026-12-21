# hotdocs-criterion: sha256:0c81ab885294f2f0b84c80078f7a1aa820d42e2304c27cddd38e952548e2219d
"""AC-PROF-010: normalize_name shortens long names and leaves 63-character names unchanged."""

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