# AC-CPIPE-011

Covers: R-CPIPE-006
Kind: generated-test

```gherkin
Given a temporary workspace with sources/c.zip, a Slack export the test builds with
  channels.json [{"id": "C1", "name": "general"}],
  users.json [{"id": "U1", "name": "ada", "real_name": "Ada", "profile": {"display_name": "Ada\ud83d"}}] and
  general/2023-11-14.json, whose bytes are the JSON text
  [{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "We ship on Friday."},
   {"type": "message", "user": "U1", "ts": "1700000060.000100", "text": "Great \ud83d news \ud83d"},
   {"type": "message", "user": "U1", "ts": "1700000120.000100", "text": "Half \ude00 a smile"}]
  (each escape written as six characters: backslash, "u" and four hex digits)
When build_conversations([<source "sources/c.zip", application/zip>], model=None) is called
Then it returns without raising, its messages count is 3 and its skipped list is empty
And its replaced list is [["sources/c.zip", 4, "general/2023-11-14.json message 2"]]

Given a stub call that records each prompt and returns a dict with an empty list for each name in its schema's "required"
When build_conversations is called on the same source with model="m" and call=stub
Then no recorded prompt contains a code point from `"\ud800"` to `"\udfff"`
And a recorded prompt contains "Great \ufffd news \ufffd" and "Half \ufffd a smile"

Given the same workspace whose export's message texts are "We ship on Friday.", "Great  news " and "Half  a smile",
  and whose user's display_name is "Ada"
When build_conversations is called on it with model="m" and call=stub
Then its replaced list is empty
And the recorded prompts are those of the export with the escape, with every "\ufffd" removed

When prompt_version() is called
Then it is the first 12 characters of the lowercase hex SHA-256 of the UTF-8 of fact-extractor's
  SYSTEM_PROMPT + "\n" + LINK_PROMPT + "\n" + json.dumps([SCHEMA, LINK_SCHEMA], sort_keys=True)
And it differs from the same hash taken with json.dumps([SCHEMA, LINK_SCHEMA]) without sort_keys
```
