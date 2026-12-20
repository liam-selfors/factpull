# hotdocs-criterion: sha256:514b5ad6c8bca3b7ab50ed18c94646088ab37504444534a9cfa65ec877bea75a
import tree_flattener


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EXPECTED = [
    {
        "name": "t",
        "columns": ["t_id", "a/b", "k~"],
        "rows": [["1", "true", "false"]],
        "pointers": [["/0", "/0/a~1b", "/0/k~0"]],
    },
    {
        "name": "t.parts",
        "columns": ["t.parts_id", "t_id"],
        "rows": [["1", "1"]],
        "pointers": [["/0/parts/0", "/0"]],
    },
    {
        "name": "t.parts.subs",
        "columns": ["t.parts.subs_id", "t.parts_id", "n"],
        "rows": [["1", "1", "1"]],
        "pointers": [["/0/parts/0/subs/0", "/0/parts/0", "/0/parts/0/subs/0/n"]],
    },
]


def _as_plain(table):
    return {
        "name": field(table, "name"),
        "columns": [c for c in field(table, "columns")],
        "rows": [list(r) for r in field(table, "rows")],
        "pointers": [list(p) for p in field(table, "pointers")],
    }


def test_ac_flat_002_child_tables_keys_links_and_order():
    tree = [{"a/b": True, "k~": False, "parts": [{"subs": [{"n": "1"}]}]}]

    result = tree_flattener.flatten(tree, "t")

    result = list(result)
    assert len(result) == len(EXPECTED), [_as_plain(t) for t in result]
    actual = [_as_plain(t) for t in result]
    assert [t["name"] for t in actual] == [t["name"] for t in EXPECTED]
    for got, want in zip(actual, EXPECTED):
        assert got == want


def test_ac_flat_002_equals_flattable_instances():
    tree = [{"a/b": True, "k~": False, "parts": [{"subs": [{"n": "1"}]}]}]

    result = tree_flattener.flatten(tree, "t")

    expected = [tree_flattener.FlatTable(**t) for t in EXPECTED]
    assert list(result) == expected