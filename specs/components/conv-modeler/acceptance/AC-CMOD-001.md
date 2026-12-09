# AC-CMOD-001

Covers: R-CMOD-001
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
When model_conversations([c1], facts, reserved=["action_item"]) is called
Then the model's entity type names are, in order, "conversation", "participant", "conversation_participant", "message",
  "fact", "entity", "entity_link", "action_item_2" and "person"
And the "message" fields are message_id string, conversation_id string, sender string, sent_at timestamp_tz null,
  start_seconds decimal(12,3) null, end_seconds decimal(12,3) null, reply_to string null, location string null, text string,
  with primary_key ["message_id"]
And "action_item_2" has fields entity_key bigint, name string and due_date string null, with primary_key ["entity_key"]
And the relationships include message_sender (message.sender -> participant.participant_id) and
  action_item_2_entity_key (action_item_2.entity_key -> entity.entity_key)

When table_name is called with "Action Item", "2nd-try", "__" and "risk"
Then it returns "action_item", "t_2nd_try", "unnamed" and "risk"
```
