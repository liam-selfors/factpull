# AC-FLAT-002

Covers: R-FLAT-003
Kind: generated-test

```gherkin
Given tree = [{"a/b": True, "k~": False, "parts": [{"subs": [{"n": "1"}]}]}]
When flatten(tree, "t") is called
Then it returns exactly, in this order:
  FlatTable(name="t", columns=["t_id", "a/b", "k~"],
    rows=[["1", "true", "false"]], pointers=[["/0", "/0/a~1b", "/0/k~0"]])
  FlatTable(name="t.parts", columns=["t.parts_id", "t_id"],
    rows=[["1", "1"]], pointers=[["/0/parts/0", "/0"]])
  FlatTable(name="t.parts.subs", columns=["t.parts.subs_id", "t.parts_id", "n"],
    rows=[["1", "1", "1"]],
    pointers=[["/0/parts/0/subs/0", "/0/parts/0", "/0/parts/0/subs/0/n"]])
```
