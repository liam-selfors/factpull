# AC-TREE-002

Covers: R-TREE-001
Kind: generated-test

```gherkin
Given a file "bad.jsonl" containing "{\"a\": 1}\n{\"a\": }\n"
When read_tree(path) is called
Then it raises TreeReadError whose message contains "invalid JSON" and "line 2"

Given a file "bad.json" containing "{\n  \"a\": 1\n  \"b\": 2\n}\n"
When read_tree(path) is called
Then it raises TreeReadError whose message contains "invalid JSON" and "line 3"
```
