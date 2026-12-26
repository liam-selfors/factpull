# AC-CTASK-006

Covers: R-CTASK-005
Kind: generated-test

```gherkin
Given a workspace w with an empty factpull.toml, and discrepancy-task's statements replaced by a stub returning [B, A],
  each {"statement": statement_id(<its target>), "target", "claim_key": "K", "claim": "c1", "entity_type": "contract",
    "sender": "-", "sent_at": "-"} with a target {"kind": "statement", "source_id", "message_id", "quote",
    "stated_value", "entity_name": "Alder", "attribute": "value", "entity_type": None}:
  B: "b.eml", "m2", "Alder is 10,000.", "10,000"; A: "a.eml", "m1", "Alder is 1,000.", "1,000"; sB, sA their ids
And a file s.csv with the lines "statement,verb,right_value,note", sA + ",not_a_fact,,", sB + ',source_wrong,"1,200",invoice'
When main(["corrections", "apply", s.csv, "--note", "bulk", "--actor", "person:ann", "--workspace", w],
    now="2026-12-26T10:00:00Z") is called
Then it returns 0, corrections.jsonl holds two records, for A (value None, note "bulk") and then B (value "1,200", note
  "invoice"), and stdout is, with XA and XB their ids,
  'a.eml "Alder is 1,000." now reads not a fact (not_a_fact XA)\n' +
  'b.eml "Alder is 10,000." now reads 1,200 (source_wrong XB)\n' +
  'Recorded 2 correction(s); 0 already recorded, 0 stale skipped, 0 row(s) not filled in.\nThe next build applies them.\n'

Given then the stub returns [B] (a build has left A out, since it isn't a fact)
When the same call is made with now "2026-12-27T10:00:00Z"
Then it returns 0, corrections.jsonl is unchanged, and stdout is
  "Recorded 0 correction(s); 2 already recorded, 0 stale skipped, 0 row(s) not filled in.\n"

Given a file t.csv with the header and sB + ",source_wrong,1300,amended"
When main(["corrections", "apply", t.csv, "--actor", "person:ann", "--workspace", w]) is called
Then corrections.jsonl gains XB's "withdrawn" record and then the new record, and stdout's first line ends
  ", replacing " + XB
```
