# AC-REC-009

Covers: R-REC-004
Kind: generated-test

```gherkin
Given the dict of a valid attribute Fact with "value_type" set to "money"
When fact_from_dict(d) is called
Then it raises RecordFormatError whose message contains "value_type"

Given the dict of a valid Fact with evidence.confidence set to the string "high"
When fact_from_dict(d) is called
Then it raises RecordFormatError whose message contains "confidence"

Given the dict of a valid Source with "kind" set to "blob"
When source_from_dict(d) is called
Then it raises RecordFormatError whose message contains "kind"

Given the dict of a valid LogicalModel whose first field has no "type" key
When model_from_dict(d) is called
Then it raises RecordFormatError whose message contains "type"

Given the dict of a valid Chunk with "start" set to "0"
When chunk_from_dict(d) is called
Then it raises RecordFormatError whose message contains "start"
```
