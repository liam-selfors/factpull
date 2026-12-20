# hotdocs-criterion: sha256:016f793d4b0c4be253a06a62c96c654438fdb1948451ce123680de9ae3936f92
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


def test_repeated_ids_get_generated_keys():
    result = tree_flattener.flatten(
        [{"id": "1", "xs": ["a"]}, {"id": "1", "xs": ["b"]}], "d"
    )
    tables = [as_plain(t) for t in result]
    expected = [
        {
            "name": "d",
            "columns": ["d_id", "id"],
            "rows": [["1", "1"], ["2", "1"]],
            "pointers": [["/0", "/0/id"], ["/1", "/1/id"]],
        },
        {
            "name": "d.xs",
            "columns": ["d.xs_id", "d_id", "value"],
            "rows": [["1", "1", "a"], ["2", "2", "b"]],
            "pointers": [
                ["/0/xs/0", "/0", "/0/xs/0"],
                ["/1/xs/0", "/1", "/1/xs/0"],
            ],
        },
    ]
    assert tables == expected


def test_xml_at_id_used_as_key():
    result = tree_flattener.flatten(
        {"order": [{"@id": "A", "line": ["p"]}, {"@id": "B"}]}, "x"
    )
    tables = [as_plain(t) for t in result]
    expected = [
        {
            "name": "x",
            "columns": ["@id"],
            "rows": [["A"], ["B"]],
            "pointers": [["/order/0/@id"], ["/order/1/@id"]],
        },
        {
            "name": "x.line",
            "columns": ["x.line_id", "x_id", "value"],
            "rows": [["1", "A", "p"]],
            "pointers": [["/order/0/line/0", "/order/0", "/order/0/line/0"]],
        },
    ]
    assert tables == expected