# AC-CPIPE-010

Covers: R-CPIPE-005
Kind: generated-test

```gherkin
Given a temporary workspace with sources/t.mbox holding 13 messages from "ada@x" whose bodies are "Note {n}." for n from
  1 to 13, except message 12 whose body is "Fred owns the launch plan.", an empty ledger folder l, and a stub call
  that returns {"facts": [{"kind": "entity", "entity_type": "action_item", "entity_name": "Launch plan", "quote":
  "Fred owns the launch plan", "confidence": 0.9}]} for a prompt containing that quote, and otherwise a dict with
  an empty list for each name in its schema's "required" (so {"facts": []} for extraction and {"groups": []} for
  party-resolver's merge call)
When build_conversations([<source "sources/t.mbox", application/mbox>], model="m", call=stub, ledger_dir=l) is called
Then no prompt contains "message 12"
And the result's batches hold a ProvenanceRow (in a batch's provenance) whose quote is "Fred owns the launch plan" and
  whose location is "message 12"
And the fact's message_id is that of message 12 as email-reader gives it
```
