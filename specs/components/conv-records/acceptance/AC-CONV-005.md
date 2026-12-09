# AC-CONV-005

Covers: R-CONV-002
Kind: generated-test

```gherkin
Given the dict of a valid Conversation whose first message has "start_seconds" set to true
When conversation_from_dict is called with it
Then it raises ConversationFormatError whose message contains "start_seconds"

When the same dict has "start_seconds" 1 and "end_seconds" 2.5
Then conversation_from_dict returns a conversation whose first message has start_seconds 1 and end_seconds 2.5

When Participant("p", "P") or Conversation("c", "s", "email") is called with positional arguments
Then it raises TypeError
```
