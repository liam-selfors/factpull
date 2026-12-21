# hotdocs-criterion: sha256:4cb1d9531c07709e6d94f19e6db854d0dba93b7848eafb7e2a4e4d54a6c21b70
import hashlib

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def expected_shorten(name):
    if len(name) <= 63:
        return name
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return name[:54] + "_" + digest


def test_ac_prof_012_shortened_table_keeps_key_and_link():
    T = "t" * 62
    parent_rows = [["1", "a"], ["2", "b"]]
    child_rows = [["1", "1", "x"], ["2", "1", "y"], ["3", "2", "z"]]

    parent = table_profiler.profile_table(T, "s.json", [T + "_id", "v"], parent_rows)
    child = table_profiler.profile_table(
        T + ".kids", "s.json", [T + ".kids_id", T + "_id", "w"], child_rows
    )

    parent_id_col = expected_shorten(T + "_id")
    child_id_col = expected_shorten(T + "_kids_id")

    # The module's shorten_name agrees with the documented rule.
    assert table_profiler.shorten_name(T + "_id") == parent_id_col
    assert table_profiler.shorten_name(T + "_kids_id") == child_id_col

    assert field(parent, "name") == T
    assert field(parent, "full_name") == T
    assert list(field(parent, "primary_key")) == [parent_id_col]

    assert field(child, "full_name") == T + "_kids"
    assert list(field(child, "primary_key")) == [child_id_col]

    parent_name = field(parent, "name")
    child_name = field(child, "name")
    rows_by_table = {parent_name: parent_rows, child_name: child_rows}

    result = table_profiler.find_relationships([parent, child], rows_by_table)
    result = list(result)

    assert len(result) == 1
    inc = result[0]
    assert field(inc, "from_table") == child_name
    assert field(inc, "from_column") == parent_id_col
    assert field(inc, "to_table") == parent_name
    assert field(inc, "to_column") == parent_id_col