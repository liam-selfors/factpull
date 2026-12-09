# AC-CONV-003

Covers: R-CONV-003
Kind: generated-test

```gherkin
Given two conversations, one titled "Café" with a message whose text is "naïve\tdone"
When write_conversations(conversations, p) then read_conversations(p) are called
Then the result equals the two conversations, the file has exactly two lines each ending in "\n",
  and the file contains "Café" as UTF-8 characters rather than a \u escape

Given a file whose lines are a valid conversation, an empty line, and "{not json"
When read_conversations is called on it
Then it raises ConversationFormatError whose message contains "3"

Given an empty list
When write_conversations([], p) is called
Then p exists and is empty, and read_conversations(p) returns []
```
