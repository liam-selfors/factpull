# hotdocs-criterion: sha256:9511cdf1ea78b531e651c8bc65df052445f222dbf3efa8be898cebe6691d1708
import hashlib

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_shorten_name_keeps_63_and_shortens_64():
    name63 = "x" * 63
    name64 = "x" * 64

    assert table_profiler.shorten_name(name63) == name63

    expected64 = "x" * 54 + "_" + hashlib.sha256(name64.encode("utf-8")).hexdigest()[:8]
    result64 = table_profiler.shorten_name(name64)
    assert result64 == expected64
    assert len(result64) == 63


def test_profile_table_applies_shorten_name_to_deduplicated_columns():
    long_name = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
    profile = table_profiler.profile_table(
        "t",
        "s.csv",
        [long_name, long_name],
        [["1", "2"]],
    )

    columns = field(profile, "columns")
    names = [field(column, "name") for column in columns]

    assert names == [
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccc_71600a92",
    ]