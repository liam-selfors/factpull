# hotdocs-criterion: sha256:c6c683db2cead05b6464e28965f7e1d832c4083e5130b7b2984f6a7fba8036c1
"""AC-FLAT-003: top-table record selection for empty, scalar and single-key trees."""

import tree_flattener


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(table):
    return {
        "name": field(table, "name"),
        "columns": list(field(table, "columns")),
        "rows": [list(r) for r in field(table, "rows")],
        "pointers": [list(p) for p in field(table, "pointers")],
    }


def test_empty_list_returns_no_tables():
    result = tree_flattener.flatten([], "e")
    assert list(result) == []


def test_none_returns_no_tables():
    result = tree_flattener.flatten(None, "e")
    assert list(result) == []


def test_scalar_string_is_one_value_record_at_root_pointer():
    result = list(tree_flattener.flatten("hello", "s"))
    assert len(result) == 1
    assert as_plain(result[0]) == {
        "name": "s",
        "columns": ["value"],
        "rows": [["hello"]],
        "pointers": [[""]],
    }
    expected = tree_flattener.FlatTable(
        name="s", columns=["value"], rows=[["hello"]], pointers=[[""]]
    )
    assert result == [expected]


def test_single_key_dict_wrapper_is_descended():
    result = list(tree_flattener.flatten({"cfg": {"a": "1"}}, "c"))
    assert len(result) == 1
    assert as_plain(result[0]) == {
        "name": "c",
        "columns": ["a"],
        "rows": [["1"]],
        "pointers": [["/cfg/a"]],
    }
    expected = tree_flattener.FlatTable(
        name="c", columns=["a"], rows=[["1"]], pointers=[["/cfg/a"]]
    )
    assert result == [expected]