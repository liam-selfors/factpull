# hotdocs-criterion: sha256:64f42666a401e6dcc12834d17bfb9389a598fed70b62636fbd8cffc93dd8a922
import table_profiler


def test_long_name_is_shortened_with_hash_suffix():
    result = table_profiler.normalize_name("A" * 70, 1)
    assert result == "a" * 54 + "_6bd5e503"
    assert len(result) == 63


def test_name_at_limit_is_unchanged():
    result = table_profiler.normalize_name("b" * 63, 1)
    assert result == "b" * 63
    assert len(result) == 63