# AC-CMOD-005

Covers: R-CMOD-001
Kind: generated-test

```gherkin
Given one conversation c1 (types.SimpleNamespace, conversation_id "c1", source_id "s", medium "chat", title None,
  started_at None, participants [], messages []) and no facts
When model_conversations([c1], []) is called
Then every field of every entity type is nullable false except exactly these, which are nullable true:
  conversation.title, conversation.started_at, participant.email, participant.handle, message.sent_at,
  message.start_seconds, message.end_seconds, message.reply_to, message.location, fact.attribute, fact.value,
  fact.value_type, fact.relation, fact.target_type, fact.target_name, fact.message_id and entity.participant_id
And conversation.medium has accepted_values ["email", "chat", "meeting", "document"] and every other field has accepted_values None
And the relationships are exactly, in order, (name, from_entity, from_fields, to_entity, to_fields, nullable):
  ("conversation_participant_conversation_id", "conversation_participant", ["conversation_id"], "conversation", ["conversation_id"], False),
  ("conversation_participant_participant_id", "conversation_participant", ["participant_id"], "participant", ["participant_id"], False),
  ("message_conversation_id", "message", ["conversation_id"], "conversation", ["conversation_id"], False),
  ("message_sender", "message", ["sender"], "participant", ["participant_id"], False),
  ("fact_message_id", "fact", ["message_id"], "message", ["message_id"], True),
  ("entity_participant_id", "entity", ["participant_id"], "participant", ["participant_id"], True),
  ("entity_link_from_entity_key", "entity_link", ["from_entity_key"], "entity", ["entity_key"], False),
  ("entity_link_to_entity_key", "entity_link", ["to_entity_key"], "entity", ["entity_key"], False)
And the primary keys are conversation ["conversation_id"], participant ["participant_id"],
  conversation_participant ["conversation_id", "participant_id"], message ["message_id"], fact ["fact_id"],
  entity ["entity_key"] and entity_link ["from_entity_key", "relation", "to_entity_key"]
```
