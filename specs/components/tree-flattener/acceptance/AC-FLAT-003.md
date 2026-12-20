# AC-FLAT-003

Covers: R-FLAT-001
Kind: generated-test

```gherkin
Given the trees [] and None
When flatten([], "e") and flatten(None, "e") are called
Then each returns []

Given the tree "hello"
When flatten("hello", "s") is called
Then it returns [FlatTable(name="s", columns=["value"], rows=[["hello"]], pointers=[[""]])]

Given the tree {"cfg": {"a": "1"}}
When flatten({"cfg": {"a": "1"}}, "c") is called
Then it returns [FlatTable(name="c", columns=["a"], rows=[["1"]], pointers=[["/cfg/a"]])]
```
