# AC-CPIPE-007

Covers: R-CPIPE-001
Kind: generated-test

```gherkin
Given sources (types.SimpleNamespace with source_id, path, media_type):
    "sources/d.html" (text/html) holding "<title>Plan</title><p>Fred owns the plan.</p>",
    "sources/e.pdf" (application/pdf) whose bytes are b"not a pdf",
    "sources/f.docx" (application/vnd.openxmlformats-officedocument.wordprocessingml.document) whose bytes are b"not a zip",
    and "sources/g.txt" (text/plain) holding "Fred owns the plan."
  and a stub call that records its calls and returns {"facts": [{"kind": "entity", "entity_type": "action_item",
    "entity_name": "Prepare plan", "quote": "Fred owns the plan", "confidence": 0.9}]}
When build_conversations(sources, model="m", call=stub) is called
Then is_conversation_source is true for d.html, e.pdf and f.docx and false for g.txt
And skipped is [["sources/e.pdf", <a message containing "e.pdf">], ["sources/f.docx", <a message containing "f.docx">]]
And sources is 1, conversations is 1, messages is 1 and facts is 1
And the stub was called once, with a user prompt that contains "\ndocument: Fred owns the plan." and not "paragraph 1"
And the "conversation" batch has one row whose medium cell is "document" and title cell is "Plan"
And the "message" batch has one row whose message_id is "sources/d.html#1" and location is "paragraph 1"
And the "fact" batch has one row whose message_id is "sources/d.html#1"
```
