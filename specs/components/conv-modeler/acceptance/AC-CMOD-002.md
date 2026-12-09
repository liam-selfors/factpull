# AC-CMOD-002

Covers: R-CMOD-002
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
Then the participant rows are ["ada@x", "Ada Lovelace", "ada@x", None] and ["bo@x", "bo@x", None, None]
And the message rows are ["m1", "c1", "ada@x", "2025-03-01T09:00:00Z", None, None, None, "message 1", "Fred owns the plan, due June 1."]
  and ["m2", "c1", "bo@x", None, "1.5", "3.0", "m1", "message 2", "OK"]
And the entity rows are ["1", "action_item", "Prepare plan", None], ["2", "person", "Ada Lovelace", "ada@x"] and ["3", "person", "Fred", None]
And the entity_link rows are [["1", "owned_by", "2"]]
And the action_item rows are [["1", "Prepare plan", "June 1"]] and the person rows are [["2", "Ada Lovelace"], ["3", "Fred"]]
And the fact batch has 4 rows; the second has value "June 1" and confidence "0.9"
```
