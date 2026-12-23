# AC-TREE-005

Covers: R-TREE-001
Kind: generated-test

```gherkin
Given a file "people.json" whose bytes are "[{\"name\": \"Zo\xff\"}]"
When read_tree(path) is called
Then it returns [{"name": "Zo\udcff"}]

Given a file "people.jsonl" whose bytes are "{\"name\": \"Bo\xff\"}\n"
When read_tree(path) is called
Then it returns [{"name": "Bo\udcff"}]
```
