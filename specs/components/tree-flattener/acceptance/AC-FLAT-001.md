# AC-FLAT-001

Covers: R-FLAT-002
Kind: generated-test

```gherkin
Given tree = {"data": [
    {"id": "7", "customer": {"name": "Acme", "city": " "},
     "items": [{"sku": "A1", "qty": "2"}, {"sku": "B2"}], "tags": ["x", "y"]},
    {"id": "8", "customer": {"name": "Bolt"},
     "items": {"sku": "C3", "qty": "1"}, "tags": []}]}
When flatten(tree, "orders") is called
Then it returns exactly these three FlatTables, in this order:
  FlatTable(name="orders", columns=["id", "customer.name", "customer.city"],
    rows=[["7", "Acme", None], ["8", "Bolt", None]],
    pointers=[["/data/0/id", "/data/0/customer/name", None],
              ["/data/1/id", "/data/1/customer/name", None]])
  FlatTable(name="orders.items", columns=["orders.items_id", "orders_id", "sku", "qty"],
    rows=[["1", "7", "A1", "2"], ["2", "7", "B2", None], ["3", "8", "C3", "1"]],
    pointers=[["/data/0/items/0", "/data/0", "/data/0/items/0/sku", "/data/0/items/0/qty"],
              ["/data/0/items/1", "/data/0", "/data/0/items/1/sku", None],
              ["/data/1/items", "/data/1", "/data/1/items/sku", "/data/1/items/qty"]])
  FlatTable(name="orders.tags", columns=["orders.tags_id", "orders_id", "value"],
    rows=[["1", "7", "x"], ["2", "7", "y"]],
    pointers=[["/data/0/tags/0", "/data/0", "/data/0/tags/0"],
              ["/data/0/tags/1", "/data/0", "/data/0/tags/1"]])
And tree is unchanged
```
