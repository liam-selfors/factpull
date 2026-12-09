# AC-FX-003

Covers: R-FX-003
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, a chunk Chunk(source_id="s", index=0, start=0, end=3, text="Ada"),
  and a stub call returning {"facts": [{"kind": "entity", "entity_type": "person", "entity_name": "Ada", "quote": "Ada", "confidence": 1}]}
When extract([chunk], model="m", call=stub, repo_root=r) is called
Then it returns one fact that is an instance of the Fact class in the tool root's gen/fp-records/fp_records.py
  (the parent of the gen directory holding fact_extractor.py)
```
