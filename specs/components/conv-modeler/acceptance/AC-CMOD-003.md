# AC-CMOD-003

Covers: R-CMOD-003
Kind: generated-test

```gherkin
Given one conversation (types.SimpleNamespace) c1: conversation_id "c1", source_id "sources/q.mbox", medium "email", title "Plan",
    started_at "2025-03-01T09:00:00Z", participants [ada@x "Ada Lovelace" email "ada@x" handle None],
    messages [m1 sender "ada@x", sent_at "2025-03-01T09:00:00Z", start_seconds None, end_seconds None, reply_to None,
              location "message 1", text "Fred owns the plan, due June 1.";
              m2 sender "bo@x", sent_at None, start_seconds 1.5, end_seconds 3.0, reply_to "m1", location "message 2", text "OK"]
  and facts, each built with fp-records (evidence source_id "sources/q.mbox", location Location(start=0, end=len(quote)) unless stated, confidence 0.9), paired with "m1":
    f1 entity action_item "Prepare plan" quote "Fred owns the plan";
    f2 attribute action_item "prepare plan" attribute "Due Date" value "June 1" value_type "date" quote "due June 1";
    f3 relationship action_item "Prepare plan" relation owned_by target person "Ada Lovelace" quote "Fred owns";
    f4 entity person "Fred" quote "Fred"
When model_conversations([c1], facts) is called
Then the action_item batch's provenance is ProvenanceRow("action_item", "1", "name", "sources/q.mbox", "message 1", "Fred owns the plan", 0.9)
  and ProvenanceRow("action_item", "1", "due_date", "sources/q.mbox", "message 1", "due June 1", 0.9)

Given the same facts paired with None instead of "m1", with f1's evidence location start 4 and end 22
When model_conversations([c1], facts) is called
Then the action_item batch's first provenance row has location "chars 4-22"
```
