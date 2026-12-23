# AC-CPIPE-009

Covers: R-CPIPE-005
Kind: generated-test

```gherkin
Given a temporary workspace with the mbox file examples/conversations/enron-brazil.mbox copied to sources/e.mbox
  (found in the nearest directory above the test file that holds it), a source for it (source_id "sources/e.mbox",
  media_type "application/mbox"), a cache directory d, and a stub call that records each prompt and returns
  {"facts": []}
And the chunks K1 of conv-chunker's chunk_conversations(<email-reader's read_email of it>, layout=1), with a reply file
  written for each in d and in d/pass-2 exactly as llm-client's call writes one (response {"facts": []}); with no
  decisions, the supersede step makes no call
When build_conversations([source], model="m", cache_dir=d, passes=2, call=<llm-client's call whose runner raises>) is
  called
Then it returns without error, so no model call was made

When one message's text is changed in the mbox, and build_conversations is called again with the recording stub
Then every prompt the stub received contains no text matching "message [0-9]+"
```
