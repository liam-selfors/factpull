# hotdocs-criterion: sha256:77dabaaa26f1363403b0386b31094915aacaae7c3c5d8aa4c99d677fbe99c7ef
"""AC-PROF-011: shorten_name keeps names of at most 63 characters and shortens
longer ones; profile_table applies it to de-duplicated column names."""

import hashlib

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_shorten_name_boundary_63_and_64():
    name63 = "x" * 63
    name64 = "x" * 64

    assert table_profiler.shorten_name(name63) == "x" * 63

    expected64 = "x" * 54 + "_" + hashlib.sha256(name64.encode("utf-8")).hexdigest()[:8]
    result64 = table_profiler.shorten_name(name64)
    assert result64 == expected64
    assert len(result64) == 63


def test_profile_table_shortens_deduplicated_column_names():
    header = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
    profile = table_profiler.profile_table(
        "t",
        "s.csv",
        [header, header],
        [["1", "2"]],
    )

    names = [field(column, "name") for column in field(profile, "columns")]

    assert names == [
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccc_71600a92",
    ]