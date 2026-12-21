# hotdocs-criterion: sha256:67f23441ec9f88ce6df1667def9e68128b01fe5b5c62e0fd6570cc2833272b72
import hashlib

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_shorten_name_boundary_63_and_64():
    name63 = "x" * 63
    name64 = "x" * 64
    assert table_profiler.shorten_name(name63) == "x" * 63
    expected64 = "x" * 54 + "_" + hashlib.sha256(name64.encode("utf-8")).hexdigest()[:8]
    assert table_profiler.shorten_name(name64) == expected64
    assert len(expected64) == 63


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
    names = [field(c, "name") for c in columns]
    assert names == [
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
        "cccccccccccccccccccccccccccccccccccccccccccccccccccccc_71600a92",
    ]
    assert names[0] == header
    assert len(names[1]) <= 63