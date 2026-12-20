# hotdocs-criterion: sha256:51a47803c1a04bf61d734dd080e3dc74c3cd9385af646cef9d51378f5473d119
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


def test_repeated_id_gets_generated_key_and_child_links_by_row_number():
    result = tree_flattener.flatten(
        [{"id": "1", "xs": ["a"]}, {"id": "1", "xs": ["b"]}], "d"
    )
    assert [as_plain(t) for t in result] == [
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


def test_at_id_column_used_as_key_and_child_without_records_left_out():
    result = tree_flattener.flatten(
        {"order": [{"@id": "A", "line": ["p"]}, {"@id": "B"}]}, "x"
    )
    assert [as_plain(t) for t in result] == [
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


def test_results_equal_flattable_instances():
    result = tree_flattener.flatten(
        [{"id": "1", "xs": ["a"]}, {"id": "1", "xs": ["b"]}], "d"
    )
    expected = [
        tree_flattener.FlatTable(
            name="d",
            columns=["d_id", "id"],
            rows=[["1", "1"], ["2", "1"]],
            pointers=[["/0", "/0/id"], ["/1", "/1/id"]],
        ),
        tree_flattener.FlatTable(
            name="d.xs",
            columns=["d.xs_id", "d_id", "value"],
            rows=[["1", "1", "a"], ["2", "2", "b"]],
            pointers=[["/0/xs/0", "/0", "/0/xs/0"], ["/1/xs/0", "/1", "/1/xs/0"]],
        ),
    ]
    assert list(result) == expected