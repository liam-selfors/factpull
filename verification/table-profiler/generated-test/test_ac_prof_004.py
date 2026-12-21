# hotdocs-criterion: sha256:722828148c9445092aaef44adc5cdb6ddd23051216aba646a0e2ae8f517b9ebf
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


def test_table_name_plus_id_is_primary_key_when_no_id_column():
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