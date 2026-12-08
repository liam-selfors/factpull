# AC-REC-005

Covers: R-REC-004
Kind: generated-test

```gherkin
Given a facts file whose second line is a fact with "kind": "opinion"
When read_facts(path) is called
Then it raises RecordFormatError whose message contains "kind" and "line 2"

Given the dict of a Source with its "content_hash" key removed
When source_from_dict(d) is called
Then it raises RecordFormatError whose message contains "content_hash"
```
