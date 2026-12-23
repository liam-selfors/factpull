# AC-CPIPE-011

Covers: R-CPIPE-006
Kind: generated-test

```gherkin
Given a temporary workspace with sources/c.zip, a Slack export the test builds with
  channels.json [{"id": "C1", "name": "general"}],
  users.json [{"id": "U1", "name": "ada", "real_name": "Ada", "profile": {"display_name": "Ada"}}] and
  general/2023-11-14.json, whose bytes are the JSON text
  [{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},
   {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great news \ud83d"}]
  (the escape written as the six characters backslash, "u", "d", "8", "3", "d")
When build_conversations([<source "sources/c.zip", application/zip>], model=None) is called
Then it returns without raising, its messages count is 2 and its skipped list is empty
And its replaced list is [["sources/c.zip", 1, "general/2023-11-14.json message 2"]]

Given a stub call that records each prompt and returns a dict with an empty list for each name in its schema's "required"
When build_conversations is called on the same source with model="m" and call=stub
Then no recorded prompt contains a code point from `"\ud800"` to `"\udfff"`
And a recorded prompt contains "Great news \ufffd"

Given the same workspace whose export's second message text is "Great news" instead
When build_conversations is called on it with model="m" and call=stub
Then its replaced list is empty
And the recorded prompts are those of the export with the escape, with "Great news \ufffd" written "Great news"
```
