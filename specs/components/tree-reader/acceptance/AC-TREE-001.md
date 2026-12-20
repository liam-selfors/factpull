# AC-TREE-001

Covers: R-TREE-001
Kind: generated-test

```gherkin
Given a file "orders.json" whose bytes are the UTF-8 byte-order mark followed by
  "[{\"id\": 7, \"total\": 1.10, \"paid\": true, \"note\": null, \"tags\": [\"a\", 2]}]"
When read_tree(path) is called
Then it returns [{"id": "7", "total": "1.10", "paid": True, "note": None, "tags": ["a", "2"]}]

Given a file "events.NDJSON" containing "{\"a\": 1}\n\n  \n{\"a\": NaN}\n"
When read_tree(path) is called
Then it returns [{"a": "1"}, {"a": "NaN"}]
```
