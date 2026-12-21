# hotdocs-criterion: sha256:617e667d0c939232132a67012dd80e9097d7b072d4d5002ce029648d4de80201
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _primary_key(name, columns, rows):
    profile = table_profiler.profile_table(name, "sources/" + name + ".csv", columns, rows)
    return list(field(profile, "primary_key"))


def test_id_column_is_primary_key():
    pk = _primary_key("orders", ["id", "order_id"], [["1", "10"], ["2", "11"]])
    assert pk == ["id"]


def test_table_name_without_trailing_s_plus_id_is_primary_key():
    pk = _primary_key("orders", ["ref", "order_id"], [["a", "10"], ["b", "11"]])
    assert pk == ["order_id"]


def test_no_key_candidate_gives_empty_primary_key():
    pk = _primary_key("events", ["what", "when"], [["a", "1"], ["a", "1"]])
    assert pk == []