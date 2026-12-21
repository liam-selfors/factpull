# hotdocs-criterion: sha256:c519848c72c0cd9bbecac64c620ab519e225b1d37e814712cd46f7eba95c83cd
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
        [
            "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
            "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
        ],
        [["1", "2"]],
    )

    columns = field(profile, "columns")
    names = [field(column, "name") for column in columns]

    assert names == [
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccc_71600a92",
    ]
    for name in names:
        assert len(name) <= 63

    # The shortened name is derived from the de-duplicated name (header + "_2").
    deduped = header + "_2"
    expected_second = deduped[:54] + "_" + hashlib.sha256(deduped.encode("utf-8")).hexdigest()[:8]
    assert names[1] == expected_second