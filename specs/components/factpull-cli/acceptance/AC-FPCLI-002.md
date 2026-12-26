# AC-FPCLI-002

Covers: R-FPCLI-002
Kind: generated-test

```gherkin
Given an empty temporary tool root (with an empty gen/ directory)
When main(["-V"]) is called
Then it prints "factpull " followed by version() and returns 0

When main([]) is called
Then stdout's first line is "usage: factpull <verb> [args]", a later line is
  "  build          Read sources, build the model, deploy and load it" (build, then 10 spaces: the longest
  verb, discrepancies, has 13 letters), another is
  "  discrepancies  List open discrepancies with their evidence", and it returns 0

When main(["frobnicate"], tool_root=root) is called
Then stderr contains "factpull: unknown verb frobnicate" and "usage: factpull <verb> [args]",
  and it returns 3

When main(["query", "select 1"], tool_root=root) is called
Then stderr contains "factpull: cannot load query-task: no module query_task in " followed by
  the path root/gen/query-task, and it returns 3
```
