# AC-FX-002

Covers: R-FX-002
Kind: generated-test

```gherkin
Given a chunk Chunk(source_id="s", index=0, start=100, end=159, text="Remi: Fred owns the plan. Deadline is June 1. Fred owns it.") and a stub call returning facts
  (1) {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan", "quote": "Fred owns", "confidence": 0.9},
  (2) {"kind": "attribute", "entity_type": "action_item", "entity_name": "prepare plan", "attribute": "due_date",
       "value": "June 1", "value_type": "date", "quote": "Deadline is June 1", "confidence": 0.8},
  (3) {"kind": "entity", "entity_type": "decision", "entity_name": "x", "quote": "never said", "confidence": 0.9},
  (4) {"kind": "entity", "entity_type": "risk", "entity_name": "y", "quote": "plan", "confidence": 0.2},
  (5) {"kind": "attribute", "entity_type": "action_item", "quote": "Fred", "confidence": 0.9} (no entity_name),
  (6) {"kind": "entity", "entity_type": "action_item", "entity_name": "prepare plan", "quote": "Fred owns", "confidence": 0.9}
When extract([chunk], model="m", call=stub) is called
Then its facts are two, in order: fact (1) with evidence source_id "s", location start 106, end 115, page None,
  quote "Fred owns", confidence 0.9; and fact (2) with location start 126, end 144 and value "June 1"
And its rejected are, in order, Rejection("s", 0, "span_not_found", item 3), Rejection("s", 0, "low_confidence", item 4),
  Rejection("s", 0, "invalid_fact", item 5) and Rejection("s", 0, "duplicate", item 6)

When extract([chunk], model="m", call=stub, min_confidence=0.1) is called
Then item 4 is kept with location start 120 and end 124
```
