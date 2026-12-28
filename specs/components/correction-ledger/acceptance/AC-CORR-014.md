# AC-CORR-014

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one run ra for "a.eml" (content_hash "ha", kind "extraction", model "m",
  prompt_version "p", pass_no 1, output_digest "d", started_at "2026-12-20T10:00:00Z") and no observations,
  current {"a.eml": "ha"}, and a record M in force: correction_id "x3", action "corrected", verb "missing", value "1500",
  actor "person:liam", at "2026-12-26T10:00:00Z", note "n", target {"kind": "missing", "source_id": "a.eml",
  "message_id": "m1", "quote": "and 1,500 for  phase two", "entity_type": "contract", "entity_name": "Alder",
  "attribute": "phase_two_value"}
When apply(ledger, current, [M]) is called (no texts)
Then M's status is "applied" and the observations end with "correction:x3"
When it is called with texts {("a.eml", "m1"): "Alder costs 1,000, AND 1,500 for phase\ntwo."}
Then M's status is "applied" (the quote is still there, whatever its case and spacing)
When it is called with texts {("a.eml", "m1"): "Alder costs 1,000."}
Then M's status row has status "not_applied" and reason "statement_gone", no run "correction:x3" is added, and no
  observation "correction:x3" is added
When it is called with texts {("a.eml", None): "Alder costs 1,000, and 1,500 for phase two."}
Then M's status is "applied" (the source's own text is used when the message has none)
When it is called with texts {("b.eml", None): "other"}
Then M's status is "applied" (a.eml has no entry, so it counts as holding the quote)
```
