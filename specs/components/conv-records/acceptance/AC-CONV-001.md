# AC-CONV-001

Covers: R-CONV-001
Kind: generated-test

```gherkin
Given Message(message_id="m1", conversation_id="c", sender="a", text="hi")
When to_dict is called on it
Then it returns {"message_id": "m1", "conversation_id": "c", "sender": "a", "sent_at": None,
  "start_seconds": None, "end_seconds": None, "reply_to": None, "text": "hi", "location": None}
  with its keys in that order

Given Conversation(conversation_id="c", source_id="s", medium="chat")
Then its participants and messages are empty lists, and a second Conversation built the same way
  does not share those lists with the first
```
