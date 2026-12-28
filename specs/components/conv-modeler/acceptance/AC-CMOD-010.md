# AC-CMOD-010

Covers: R-CMOD-006
Kind: generated-test

```gherkin
Given conversation c1 (types.SimpleNamespace, conversation_id "c1", source_id "s", medium "email", title "T", started_at None)
  with participant "a@x" ("A", email and handle None) and messages m1 (sender "a@x", sent_at "2026-01-05T09:00:00Z",
  location "message 1") and m2 (sender "a@x", sent_at "2026-01-07T09:00:00Z", location "message 2"), each with text
  "t" and the other fields None
And facts built with fp-records, in this order:
  f1 attribute project "Alpha" attribute "cost" value "2000" quote "Alpha costs 2000" (evidence source_id "s", location
    start 0 end 16, confidence 0.9), paired with "m1";
  a1 attribute project "Lighthouse" attribute "sponsor" value "Dana" quote "Dana backs Lighthouse" (evidence source_id
    "s", a Location with every field None, confidence 1.0), paired with "m2" (added by a person)
And A = {"correction_id": "x3", "actor": "person:ann", "at": "2026-12-27T10:00:00Z", "value": "Dana", "added": True}
When model_conversations([c1], [f1, a1]) is called
Then the project table has fields entity_key, name, cost and sponsor, and rows ["1", "Alpha", "2000", None] and
  ["2", "Lighthouse", None, "Dana"], and the fact table has two rows
When model_conversations([c1], [f1, a1], current=[["K1", "2000", None, None], ["K2", "Dana", None, A]]) is called
Then the rows are the same, and the sponsor cell's provenance row has source_id "s", quote "Dana backs Lighthouse",
  confidence 1.0 and location "message 2; entered by person:ann at 2026-12-27T10:00:00Z (x3)"
Given also f2 attribute project "Lighthouse" attribute "sponsor" value "Dana" quote "Dana sponsors it" (evidence
  source_id "s", location start 3 end 19, confidence 0.8), paired with "m1" (an extraction found it later), after a1
When model_conversations([c1], [f1, a1, f2], current=[["K1", "2000", None, None], ["K2", "Dana", None, A],
  ["K2", "Dana", None, None]]) is called
Then the project table still has two rows, the Lighthouse row's sponsor is "Dana", and the sponsor cell's provenance
  row has quote "Dana sponsors it" and location "message 1" (the extracted fact names the source, though a1 is said
  later)
```
