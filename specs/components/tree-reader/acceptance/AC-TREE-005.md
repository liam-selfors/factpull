# AC-TREE-005

Covers: R-TREE-001
Kind: generated-test

```gherkin
Given a file "people.json" whose bytes are "[{\"name\": \"Jos\xe9\"}]" (cp1252)
When read_tree(path) is called
Then it returns [{"name": "José"}]

Given a file "people.jsonl" whose bytes are the text "{\"name\": \"José\"}\n" in UTF-16 LE after the mark "\xff\xfe"
When read_tree(path) is called
Then it returns [{"name": "José"}]

Given a file "notes.json" whose bytes are "[{\"a\": \"caf\xc3\xa9\", \"b\": \"x\xff\"}]" (UTF-8 with one bad byte)
When read_tree(path) is called
Then it returns [{"a": "café", "b": "x\udcff"}]
```
