# AC-CMOD-006

Covers: R-CMOD-002
Kind: generated-test

```gherkin
Given conversation c1 (types.SimpleNamespace, conversation_id "c1", source_id "s", medium "email", title "T", started_at None)
  whose participants list holds "a@x" ("A") twice and "b@x" ("B"), each with email and handle None, and whose messages are
  m1 from "a@x" and m2 from "z@x" (not a participant), each with text "t" and the other message fields None
And facts built with fp-records (evidence source_id "s", location start 0 end 1, quote "t", confidence 0.9), all paired with "m1":
  g1 attribute risk "R1" attribute "Due Date" value "May" ; g2 attribute risk "R1" attribute "due_date" value "June" ;
  g3 attribute risk "R2" attribute "Severity" value "high" ; g4 attribute action_item "A1" attribute "Owner" value "Bo" ;
  g5 attribute risk "r1" attribute "Due Date" value "July"
When model_conversations([c1], facts) is called
Then the conversation_participant rows are exactly ["c1", "a@x"], ["c1", "b@x"] and ["c1", "z@x"]
And the participant rows are ["a@x", "A", None, None], ["b@x", "B", None, None] and ["z@x", "z@x", None, None]
And the risk table's fields are entity_key, name, due_date, due_date_2 and severity,
  and its rows are ["1", "R1", "July", "June", None] and ["2", "R2", None, None, "high"] (g5 is said last: same message and start, later in facts)
And the action_item table's fields are entity_key, name and owner, and its rows are [["3", "A1", "Bo"]]
```
