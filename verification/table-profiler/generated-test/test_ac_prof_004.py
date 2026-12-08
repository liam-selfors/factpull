# hotdocs-criterion: sha256:96a6657855a58c7d9854a3f0f902188fef22343d28217671b7d483cd6030df7d
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_primary_key_prefers_column_named_id():
    profile = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        ["id", "order_id"],
        [["1", "10"], ["2", "11"]],
    )
    assert list(field(profile, "primary_key")) == ["id"]


def test_primary_key_uses_table_singular_id_column():
    profile = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        ["ref", "order_id"],
        [["a", "10"], ["b", "11"]],
    )
    assert list(field(profile, "primary_key")) == ["order_id"]


def test_primary_key_empty_when_no_key_candidate():
    profile = table_profiler.profile_table(
        "events",
        "sources/events.csv",
        ["what", "when"],
        [["a", "1"], ["a", "1"]],
    )
    assert list(field(profile, "primary_key")) == []