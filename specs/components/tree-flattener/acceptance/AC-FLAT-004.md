# AC-FLAT-004

Covers: R-FLAT-003
Kind: generated-test

```gherkin
Given a top list whose two records repeat the id "1"
When flatten([{"id": "1", "xs": ["a"]}, {"id": "1", "xs": ["b"]}], "d") is called
Then it returns, in this order,
  FlatTable(name="d", columns=["d_id", "id"], rows=[["1", "1"], ["2", "1"]],
    pointers=[["/0", "/0/id"], ["/1", "/1/id"]])
  FlatTable(name="d.xs", columns=["d.xs_id", "d_id", "value"],
    rows=[["1", "1", "a"], ["2", "2", "b"]],
    pointers=[["/0/xs/0", "/0", "/0/xs/0"], ["/1/xs/0", "/1", "/1/xs/0"]])

Given XML-shaped records keyed by "@id"
When flatten({"order": [{"@id": "A", "line": ["p"]}, {"@id": "B"}]}, "x") is called
Then it returns, in this order,
  FlatTable(name="x", columns=["@id"], rows=[["A"], ["B"]],
    pointers=[["/order/0/@id"], ["/order/1/@id"]])
  FlatTable(name="x.line", columns=["x.line_id", "x_id", "value"],
    rows=[["1", "A", "p"]], pointers=[["/order/0/line/0", "/order/0", "/order/0/line/0"]])
```
