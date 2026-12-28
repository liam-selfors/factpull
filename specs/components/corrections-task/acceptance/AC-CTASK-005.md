# AC-CTASK-005

Covers: R-CTASK-004
Kind: generated-test

```gherkin
Given a workspace w with an empty factpull.toml, and discrepancy-task's statements replaced by a stub returning [B],
  {"statement": sB = statement_id(T), "target": T = {"kind": "statement", "source_id": "b.eml", "message_id": "m2",
    "quote": "Alder is\n10,000.", "stated_value": "10,000", "entity_name": "Alder", "attribute": "value", "entity_type":
    None}, "claim_key": "K", "claim": "c1", "entity_type": "contract", "sender": "-", "sent_at": "-"}
And a file s.csv with lines "statement,verb,right_value,note", sB + ",misread,5,n" and
  "s:0123456789abcdef,misread,7,n" (a statement the last build no longer has)
When main(["corrections", "apply", s.csv, "--workspace", w]) is called
Then it returns 1, corrections.jsonl does not exist, and stderr is exactly these lines:
  "factpull: nothing recorded: 1 row(s) of <s.csv> need a look",
  "  line 3: s:0123456789abcdef is not in the last build; its source changed, or it was corrected as not a fact",
  "  --skip-stale records the others"

When the same call is made with "--skip-stale", "--actor", "person:ann" added
Then it returns 0, corrections.jsonl holds one record, for B, and stdout is, with X that record's correction_id,
  'b.eml "Alder is 10,000." now reads 5 (misread X)\n' +
  'Recorded 1 correction(s); 0 already recorded, 1 stale skipped, 0 row(s) not filled in.\nThe next build applies them.\n'

Given a file t.csv with the header, sB + ",source_wrong,'-5 cm,first" and sB + ",source_wrong,-5  cm,second", and an empty
  ledger directory
When main(["corrections", "apply", t.csv, "--workspace", w]) is called
Then corrections.jsonl holds one record, with value "-5 cm" and note "first" (the rows say the same)
```
