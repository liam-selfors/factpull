# AC-LED-001

Covers: R-LED-001
Kind: generated-test

```gherkin
Given the fact dict f = {"kind": "attribute", "entity_type": "decision", "entity_name": "  Case   Thickness ", "attribute": "Value",
  "value": "2.5 cm", "value_type": "quantity", "target_type": null, "target_name": null, "relation": null,
  "evidence": {"source_id": "s", "location": {"start": 0, "end": 3}, "quote": "2.5", "confidence": 0.8}}
When claim_key(f) is called
Then it returns "attribute|decision|case thickness|value"
And claim_key of f with value "3 cm" is the same
And claim_key of {"kind": "relationship", "entity_type": "answer", "entity_name": "Use systemd", "relation": "Answers",
  "target_type": "open_question", "target_name": "Restart on boot?"} is "relationship|answer|use systemd|answers|open_question|restart on boot?"
And claim_key of {"kind": "entity", "entity_type": "risk", "entity_name": "MAE  Flood"} is "entity|risk|mae flood"
And normalize(None) is "" and normalize(" A\tB ") is "a b"
And run_id("s", "h", "m", "p", 2, "d") is the first 16 hex characters of sha256("s|h|m|p|2|d")
And observation_id("r", f) is the first 16 hex characters of sha256("r|" + json.dumps(f, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
```
