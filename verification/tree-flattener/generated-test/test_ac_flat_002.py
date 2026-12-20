# hotdocs-criterion: sha256:d286b4fc14f4066ca92d4a5ee0177781f53e3008a8a518bb3f9eac47acbfcdb0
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
        "columns": list(field(table, "columns")),
        "rows": [list(r) for r in field(table, "rows")],
        "pointers": [list(p) for p in field(table, "pointers")],
    }


def test_ac_flat_002_child_tables_keys_links_and_order():
    tree = [{"a/b": True, "k~": False, "parts": [{"subs": [{"n": "1"}]}]}]

    result = tree_flattener.flatten(tree, "t")

    assert isinstance(result, list)
    assert len(result) == len(EXPECTED), [field(t, "name") for t in result]

    actual = [_as_plain(t) for t in result]
    for i, (got, want) in enumerate(zip(actual, EXPECTED)):
        assert got["name"] == want["name"], (i, got)
        assert got["columns"] == want["columns"], (i, got)
        assert got["rows"] == want["rows"], (i, got)
        assert got["pointers"] == want["pointers"], (i, got)

    assert actual == EXPECTED


def test_ac_flat_002_equals_flattable_values():
    tree = [{"a/b": True, "k~": False, "parts": [{"subs": [{"n": "1"}]}]}]

    result = tree_flattener.flatten(tree, "t")

    expected = [tree_flattener.FlatTable(**e) for e in EXPECTED]
    assert result == expected