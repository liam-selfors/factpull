# hotdocs-criterion: sha256:d46fcb9d10f0141dd14f5f8c7c34fc17363f1b7c53bbbf3b91509811489a8558
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_primary_key_prefers_id_column():
    profile = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        ["id", "order_id"],
        [["1", "10"], ["2", "11"]],
    )
    assert list(field(profile, "primary_key")) == ["id"]


def test_primary_key_uses_table_name_without_trailing_s_plus_id():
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