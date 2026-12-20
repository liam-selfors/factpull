# hotdocs-criterion: sha256:36b3ea4e9016fff79a0f0c4aafb029a6130642b9c1dda570a0f1fe940301cdb3
import tree_flattener


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(tables):
    return [
        {
            "name": field(t, "name"),
            "columns": list(field(t, "columns")),
            "rows": [list(r) for r in field(t, "rows")],
            "pointers": [list(p) for p in field(t, "pointers")],
        }
        for t in tables
    ]


def test_empty_list_returns_empty():
    assert tree_flattener.flatten([], "e") == []


def test_none_returns_empty():
    assert tree_flattener.flatten(None, "e") == []


def test_scalar_string_is_one_value_record():
    result = tree_flattener.flatten("hello", "s")
    assert isinstance(result, list)
    assert as_plain(result) == [
        {
            "name": "s",
            "columns": ["value"],
            "rows": [["hello"]],
            "pointers": [[""]],
        }
    ]


def test_scalar_string_equals_flattable():
    result = tree_flattener.flatten("hello", "s")
    expected = tree_flattener.FlatTable(
        name="s", columns=["value"], rows=[["hello"]], pointers=[[""]]
    )
    assert result == [expected]


def test_single_key_dict_is_descended():
    result = tree_flattener.flatten({"cfg": {"a": "1"}}, "c")
    assert as_plain(result) == [
        {
            "name": "c",
            "columns": ["a"],
            "rows": [["1"]],
            "pointers": [["/cfg/a"]],
        }
    ]


def test_single_key_dict_equals_flattable():
    result = tree_flattener.flatten({"cfg": {"a": "1"}}, "c")
    expected = tree_flattener.FlatTable(
        name="c", columns=["a"], rows=[["1"]], pointers=[["/cfg/a"]]
    )
    assert result == [expected]