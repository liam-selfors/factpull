# hotdocs-criterion: sha256:ddf5fad8e8cdf543fc44702442d82f98a11e8187a3c3a203b99084e38a556498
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


def _plain(value):
    return [list(row) for row in value]


def test_flatten_builds_columns_cells_and_pointers():
    tree = make_tree()
    before = copy.deepcopy(tree)

    result = tree_flattener.flatten(tree, "orders")

    assert isinstance(result, list)
    assert len(result) == 3

    for actual, expected in zip(result, EXPECTED):
        assert field(actual, "name") == expected["name"]
        assert list(field(actual, "columns")) == expected["columns"]
        assert _plain(field(actual, "rows")) == expected["rows"]
        assert _plain(field(actual, "pointers")) == expected["pointers"]

    assert tree == before


def test_flatten_returns_flattable_instances_equal_to_expected():
    tree = make_tree()
    result = tree_flattener.flatten(tree, "orders")
    expected = [tree_flattener.FlatTable(**e) for e in EXPECTED]
    assert result == expected
    assert tree == make_tree()