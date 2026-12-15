# AC-CONV-006

Covers: R-CONV-002
Kind: generated-test

```gherkin
Given the to_dict of a Conversation with every field set (title, started_at), holding one Participant with every field
  set (email, handle) and one Message with every field set (sent_at, start_seconds, end_seconds, reply_to, location)
When conversation_from_dict is called with any one required key removed, and again with it set to None:
  conversation_id, source_id or medium; the participant's participant_id or display_name;
  the message's message_id, conversation_id, sender or text
Then each call raises ConversationFormatError whose message contains that key

When it is called with any one optional key removed: title, started_at, participants or messages;
  the participant's email or handle; the message's sent_at, start_seconds, end_seconds, reply_to or location
Then it returns a Conversation in which that field is None, or [] for participants and messages,
  and every other field equals the original

When it is called with any one of those optional keys other than participants and messages set to None
Then it returns a Conversation in which that field is None

When it is called with any one of title, started_at, the participant's email or handle, or the message's sent_at,
  reply_to or location set to 5
Then it raises ConversationFormatError whose message contains that key
```
