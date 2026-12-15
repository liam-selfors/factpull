# AC-CONV-002

Covers: R-CONV-002
Kind: generated-test

```gherkin
Given a Conversation "c" from source "sources/a.vtt", medium "meeting", title "Standup",
  one Participant("speaker:Ada", "Ada") and two Messages from "speaker:Ada" with start_seconds 0.0 and 4.5
When conversation_from_dict(to_dict(conversation)) is called
Then it returns a Conversation equal to the original whose participants and messages are dataclass instances

When conversation_from_dict is called with that dict's "medium" set to "document"
Then it returns a Conversation whose medium is "document"

When conversation_from_dict is called with that dict's "medium" set to "fax"
Then it raises ConversationFormatError whose message contains "medium"

When it is called with the first message's "sender" removed
Then it raises ConversationFormatError whose message contains "sender"

When it is called with "messages" set to "none"
Then it raises ConversationFormatError whose message contains "messages"
```
