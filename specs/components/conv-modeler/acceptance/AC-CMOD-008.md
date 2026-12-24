# AC-CMOD-008

Covers: R-CMOD-005
Kind: generated-test

```gherkin
Given conversation c1 (types.SimpleNamespace, conversation_id "c1", source_id "s", medium "email", title "T", started_at None)
  with participant "a@x" ("A", email and handle None) and messages m1 (sent_at "2024-03-04T10:00:00Z") and
  m2 (sent_at "2024-01-15T09:00:00Z"), each from "a@x" with text "t" and the other message fields None
And facts built with fp-records (evidence source_id "s", location start 0 end 1, confidence 0.9), in this order:
  f1 attribute project "Project Alpha" attribute "cost" value "$2,000" quote "costs $2,000", paired with "m1";
  f2 attribute project "Project Alpha" attribute "cost" value "1000" quote "costs 1000", paired with "m2";
  f3 attribute project "Proj. Alpha" attribute "cost" value "1000" quote "about 1000", paired with "m2"
When model_conversations([c1], facts) is called
Then the project table's rows are ["1", "Project Alpha", "$2,000"] and ["2", "Proj. Alpha", "1000"]
  (f1 is said last for Project Alpha, though f2 comes after it)

When model_conversations([c1], facts, current=[["K", "$2,000", None], ["K", "$2,000", None], ["K", "$2,000", None]])
  is called (one claim K joins both spellings)
Then the project table's rows are ["1", "Project Alpha", "$2,000"] and ["2", "Proj. Alpha", "$2,000"]
And the provenance rows for both cost cells have source_id "s" and quote "costs $2,000" (f1 states the claim's value,
  though it is about the other spelling)

When model_conversations is called with current [["K", "1500", {"actor": "person:liam", "at": "2026-12-24T10:00:00Z",
  "note": "checked the invoice"}]] for every fact
Then both rows' cost is "1500"
And each cost cell's provenance row has source_id "factpull resolve", location "2026-12-24T10:00:00Z",
  quote "person:liam: checked the invoice" and confidence 1.0

When model_conversations is called with current [["K", None, None], None, None]
Then row 1's cost is None, and its provenance row has source_id "", location "", confidence 0.0 and quote
  "no current value for claim K"
And row 2's cost is None, and its provenance row's quote is "no claim"
```
