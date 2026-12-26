# AC-CMOD-009

Covers: R-CMOD-006
Kind: generated-test

```gherkin
Given conversation c1 (types.SimpleNamespace, conversation_id "c1", source_id "s", medium "email", title "T", started_at None)
  with participants "a@x" ("A") and "b@x" ("B") (email and handle None) and messages
  m1 (sender "a@x", sent_at "2026-01-05T09:00:00Z", location "message 1") and
  m2 (sender "b@x", sent_at "2026-01-07T09:00:00Z", location "message 2"), each with text "t" and the other fields None
And facts built with fp-records (evidence source_id "s", location start 0 end 1, confidence 0.9), in this order:
  f1 attribute contract "Alder" attribute "value" value "1,000" quote "worth 1,000", paired with "m1";
  f2 attribute contract "Alder" attribute "value" value "10,000" quote "worth 10,000", paired with "m2"
And C = {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T10:00:00Z", "value": "1000"}
When model_conversations([c1], facts, current=[["K", "1000", None, None], ["K", "1000", None, C]]) is called
Then the contract table's row is ["1", "Alder", "1000"]
And the value cell's provenance row has source_id "s", quote "worth 10,000" and location
  "message 2; corrected x1 by person:liam at 2026-12-26T10:00:00Z" (f2, corrected, is said last)

When model_conversations([c1], facts, current=[["K", "10000", None], ["K", "10000", None]]) is called (withdrawn)
Then the row is ["1", "Alder", "10,000"] and the value cell's provenance row has quote "worth 10,000" and location
  "message 2"
When model_conversations([c1], facts, current=[["K", "1000", None], ["K", "10000", None]]) is called
Then the row is ["1", "Alder", "1,000"] and the value cell's provenance row has quote "worth 1,000" and location
  "message 1" (f1's "1,000" is the claim's value written another way)

When model_conversations([c1], facts, current=[["K", "1200", None, None], ["K", "1200", None, dict(C, value="1200")]])
  is called
Then the row is ["1", "Alder", "1200"] and the value cell's provenance location is
  "message 2; corrected x1 by person:liam at 2026-12-26T10:00:00Z"
When it is called with current [["K", "1000", None, dict(C, correction_id="x0")], ["K", "1000", None, None]] and f2's
  value "1000"
Then the value cell's provenance row has quote "worth 10,000" and location "message 2" (f2 states the value and
  is said last; f1's correction is not shown)
```
