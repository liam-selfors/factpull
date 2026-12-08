# hotdocs-criterion: sha256:2210e57799b22054d9533972a903da6193a6edb63b55dc8d8ac06facd2624d6b
"""AC-PROF-004: profile_table chooses the primary key per the "Profiles and keys" rules."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _primary_key(name, columns, rows):
    profile = table_profiler.profile_table(name, "sources/" + name + ".csv", columns, rows)
    return list(field(profile, "primary_key"))


def test_key_candidate_named_id_is_primary_key():
    pk = _primary_key("orders", ["id", "order_id"], [["1", "10"], ["2", "11"]])
    assert pk == ["id"]


def test_table_name_without_trailing_s_plus_id_is_primary_key():
    pk = _primary_key("orders", ["ref", "order_id"], [["a", "10"], ["b", "11"]])
    assert pk == ["order_id"]


def test_no_key_candidate_gives_empty_primary_key():
    pk = _primary_key("events", ["what", "when"], [["a", "1"], ["a", "1"]])
    assert pk == []