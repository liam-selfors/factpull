# hotdocs-criterion: sha256:e86aeb10f77c79da392d01912d59d49ef705ceabb35022428388e66cdd366f2e
import table_profiler


def test_long_name_is_shortened_with_hash_suffix():
    result = table_profiler.normalize_name("A" * 70, 1)
    expected = "a" * 54 + "_6bd5e503"
    assert result == expected
    assert len(result) == 63


def test_name_at_limit_is_unchanged():
    result = table_profiler.normalize_name("b" * 63, 1)
    assert result == "b" * 63
    assert len(result) == 63