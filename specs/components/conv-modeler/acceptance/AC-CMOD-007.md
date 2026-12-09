# AC-CMOD-007

Covers: R-CMOD-002
Kind: generated-test

```gherkin
Given conversations (types.SimpleNamespace) c1 and c2, source_id "s", medium "email", no messages:
  c1 participants [participant_id "lk@x", display_name "lk@x", email "lk@x", handle None]
  c2 participants [participant_id "lk@x", display_name "Louise Kitchen", email None, handle "lk"]
And one fp-records fact: entity person "louise kitchen" (evidence source_id "s", location start 0 end 1, quote "L", confidence 0.9), paired with None
When model_conversations([c1, c2], facts) is called
Then the participant rows are exactly [["lk@x", "Louise Kitchen", "lk@x", "lk"]]
And the entity rows are [["1", "person", "louise kitchen", "lk@x"]]
And the person table's fields entity_key and name are not nullable, its primary_key is ["entity_key"],
  and its relationship person_entity_key has nullable False
```
