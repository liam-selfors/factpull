# AC-BUILD-034

Covers: R-BUILD-011
Kind: generated-test

```gherkin
Given the first workspace w, script and fake dmt of AC-BUILD-032, with the DuckDB file also holding a correction table
  created like the others from correction-ledger entity_type(), and w/.factpull/ledger/corrections.jsonl holding one
  correction-ledger record: correction_id "x1", at "2026-12-26T10:00:00Z", action "corrected", actor "person:liam",
  note "n", verb "source_wrong", value "1000", target {"kind": "statement", "source_id": <standup.vtt's source id>,
  "message_id": None, "quote": "We ship Friday.", "stated_value": "10,000", "entity_name": "Alder", "attribute":
  "value", "entity_type": None}
And the test replaces correction-ledger's uncovered with a stub that records its arguments and returns
  [{"message": "correction x1 doesn't cover another reading of the same sentence: M. Run: C"}]
When main(["build", "--workspace", w]) is called
Then it returns 0, the stub was called once, with w/.factpull/ledger, a list, and a dict whose keys include
  standup.vtt's source id, and the line after "Corrections: 0 applied, 1 not applied, 0 disputed" and
  "  x1 <standup.vtt's source id>: statement_gone" is
  "  correction x1 doesn't cover another reading of the same sentence: M. Run: C"

Given instead the stub returns []
Then stdout has no line containing "doesn't cover"
```
