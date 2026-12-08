# AC-TMOD-002

Covers: R-TMOD-002
Kind: generated-test

```gherkin
Given a profile from profile_table("events", "sources/events.csv", ["what", "events_key"],
  [["a", "x"], ["a", "x"]]) (primary_key [])
When build_model([profile], []) is called
Then the entity "events" has fields named ["events_key_2", "what", "events_key"],
  the first of type "bigint", nullable False, description "Row number in the source, from 1.",
  and primary_key ["events_key_2"]
  and surrogate_key_name("orders") returns "orders_key"
```
