# hotdocs-criterion: sha256:bc1a9381d24c5d2540003f1a4ba5b487ef7deb0a1eb75d88b9610709c1063935
"""AC-PROF-004: profile_table chooses the primary key as the interface's
"Profiles and keys" section states (covers R-PROF-003)."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_column_named_id_is_primary_key():
    profile = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        ["id", "order_id"],
        [["1", "10"], ["2", "11"]],
    )
    assert list(field(profile, "primary_key")) == ["id"]


def test_table_name_id_column_is_primary_key():
    profile = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        ["ref", "order_id"],
        [["a", "10"], ["b", "11"]],
    )
    assert list(field(profile, "primary_key")) == ["order_id"]


def test_no_key_candidate_gives_empty_primary_key():
    profile = table_profiler.profile_table(
        "events",
        "sources/events.csv",
        ["what", "when"],
        [["a", "1"], ["a", "1"]],
    )
    assert list(field(profile, "primary_key")) == []