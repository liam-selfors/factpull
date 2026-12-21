# hotdocs-criterion: sha256:a9d260e31b102fd578e60080aa58cc3b1e431f67f4849cac49378297cafb08dd
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _primary_key(name, columns, rows):
    profile = table_profiler.profile_table(name, "sources/" + name + ".csv", columns, rows)
    return list(field(profile, "primary_key"))


def test_primary_key_prefers_column_named_id():
    assert _primary_key("orders", ["id", "order_id"], [["1", "10"], ["2", "11"]]) == ["id"]


def test_primary_key_uses_table_name_without_trailing_s_plus_id():
    assert _primary_key("orders", ["ref", "order_id"], [["a", "10"], ["b", "11"]]) == ["order_id"]


def test_primary_key_empty_when_no_key_candidate():
    assert _primary_key("events", ["what", "when"], [["a", "1"], ["a", "1"]]) == []