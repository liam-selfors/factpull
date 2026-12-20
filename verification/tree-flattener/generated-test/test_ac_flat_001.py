# hotdocs-criterion: sha256:1df4fade7bc9f71dbd1bd09657715caea6f3eb9216ae32ef148bd495f5ae5d9b
import copy

import tree_flattener


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_tree():
    return {"data": [
        {"id": "7", "customer": {"name": "Acme", "city": " "},
         "items": [{"sku": "A1", "qty": "2"}, {"sku": "B2"}], "tags": ["x", "y"]},
        {"id": "8", "customer": {"name": "Bolt"},
         "items": {"sku": "C3", "qty": "1"}, "tags": []}]}


EXPECTED = [
    {
        "name": "orders",
        "columns": ["id", "customer.name", "customer.city"],
        "rows": [["7", "Acme", None], ["8", "Bolt", None]],
        "pointers": [["/data/0/id", "/data/0/customer/name", None],
                     ["/data/1/id", "/data/1/customer/name", None]],
    },
    {
        "name": "orders.items",
        "columns": ["orders.items_id", "orders_id", "sku", "qty"],
        "rows": [["1", "7", "A1", "2"], ["2", "7", "B2", None], ["3", "8", "C3", "1"]],
        "pointers": [["/data/0/items/0", "/data/0", "/data/0/items/0/sku", "/data/0/items/0/qty"],
                     ["/data/0/items/1", "/data/0", "/data/0/items/1/sku", None],
                     ["/data/1/items", "/data/1", "/data/1/items/sku", "/data/1/items/qty"]],
    },
    {
        "name": "orders.tags",
        "columns": ["orders.tags_id", "orders_id", "value"],
        "rows": [["1", "7", "x"], ["2", "7", "y"]],
        "pointers": [["/data/0/tags/0", "/data/0", "/data/0/tags/0"],
                     ["/data/0/tags/1", "/data/0", "/data/0/tags/1"]],
    },
]


def as_plain(table):
    return {
        "name": field(table, "name"),
        "columns": [c for c in field(table, "columns")],
        "rows": [list(r) for r in field(table, "rows")],
        "pointers": [list(p) for p in field(table, "pointers")],
    }


def test_flatten_builds_columns_cells_and_pointers():
    tree = make_tree()
    original = copy.deepcopy(tree)

    result = tree_flattener.flatten(tree, "orders")

    tables = list(result)
    assert len(tables) == 3
    actual = [as_plain(t) for t in tables]
    for got, want in zip(actual, EXPECTED):
        assert got["name"] == want["name"]
        assert got["columns"] == want["columns"]
        assert got["rows"] == want["rows"]
        assert got["pointers"] == want["pointers"]
    assert actual == EXPECTED


def test_flatten_returns_flattable_instances_equal_to_expected():
    tree = make_tree()
    result = tree_flattener.flatten(tree, "orders")
    expected = [
        tree_flattener.FlatTable(
            name=e["name"], columns=e["columns"], rows=e["rows"], pointers=e["pointers"]
        )
        for e in EXPECTED
    ]
    assert list(result) == expected


def test_flatten_leaves_tree_unchanged():
    tree = make_tree()
    original = copy.deepcopy(tree)

    tree_flattener.flatten(tree, "orders")

    assert tree == original
    assert tree == make_tree()