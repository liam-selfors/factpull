# AC-REC-010

Covers: R-REC-005
Kind: generated-test

```gherkin
Given Source(source_id="s", kind="text", content_hash=64 "0" characters)
When it is constructed
Then its path, media_type are None and its meta is {}

Given two EntityType(name="a") instances x and y
When "f" is appended to x.source_ids
Then y.source_ids is still []

Given Field(name="id", type="bigint")
When it is constructed
Then its nullable is True, its description and accepted_values are None

Given Evidence(source_id="s", location=Location(), quote="q")
When it is constructed
Then its confidence is 1.0 and every field of its location is None

Given LogicalModel()
When it is constructed
Then its entity_types and relationships are both []
```
