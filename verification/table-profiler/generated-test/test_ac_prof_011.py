# hotdocs-criterion: sha256:a2ecb6d4f99da06aad54539ed7ac2dad74b06203800b14955e7ff3f2d4b565e3
import hashlib

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_shorten_name_keeps_63_and_shortens_64():
    name63 = "x" * 63
    name64 = "x" * 64

    assert table_profiler.shorten_name(name63) == "x" * 63

    expected = "x" * 54 + "_" + hashlib.sha256(name64.encode("utf-8")).hexdigest()[:8]
    result = table_profiler.shorten_name(name64)
    assert result == expected
    assert len(result) == 63


def test_profile_table_shortens_deduplicated_column_names():
    header = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
    profile = table_profiler.profile_table(
        "t",
        "s.csv",
        [header, header],
        [["1", "2"]],
    )

    columns = field(profile, "columns")
    names = [field(column, "name") for column in columns]

    assert names == [
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccc_71600a92",
    ]