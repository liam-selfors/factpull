# AC-CTASK-004

Covers: R-CTASK-004
Kind: generated-test

```gherkin
Given a workspace w with an empty factpull.toml, and discrepancy-task's statements replaced by a stub returning [B, A],
  each {"statement": statement_id(<its target>), "target", "claim_key": "K", "claim": "c1", "entity_type": "contract",
    "sender": "-", "sent_at": "-"} with a target {"kind": "statement", "source_id", "message_id", "quote",
    "stated_value", "entity_name": "Alder", "attribute": "value", "entity_type": None}:
  B: "b.eml", "m2", "Alder is 10,000.", "10,000"; A: "a.eml", "m1", "Alder is 1,000.", "1,000"; sB, sA their ids
And a file bad.csv with the header "statement,verb,right_value,note" on line 1 and then, one per line from line 2,
  "123,misread,5,n"; sB + ",,5,n"; sB + ",wrong,5,n"; sB + ",misread,5,"; sB + ",not_a_fact,5,n"; sB + ",misread,,n";
  sB + ",misread,1.23E+15,n"; sB + ",misread,#REF!,n"; sB + ",misread,=A1,n"; sB + ",misread,1/5/2026,n";
  sB + ",misread,10000,n"; sA + ",misread,5,n"; sA + ",misread,6,n"
When main(["corrections", "apply", bad.csv, "--skip-stale", "--workspace", w]) is called
Then it returns 1, stdout is empty, corrections.jsonl does not exist, and stderr is exactly these lines:
  "factpull: nothing recorded: 12 row(s) of <bad.csv> need a look",
  "  line 2: no statement id; add a missing fact with factpull correct --missing",
  "  line 3: say what is wrong in verb: source_wrong, misread or not_a_fact",
  "  line 4: verb is wrong; use source_wrong, misread or not_a_fact",
  "  line 5: no note; say why, or give --note for the whole sheet",
  "  line 6: not_a_fact takes no right_value",
  "  line 7: no right_value",
  "  line 8: right_value 1.23E+15 looks changed by a spreadsheet program; format the column as text and type it again",
  "  line 9: right_value #REF! looks changed by a spreadsheet program; format the column as text and type it again",
  "  line 10: right_value =A1 looks changed by a spreadsheet program; format the column as text and type it again",
  "  line 11: right_value 1/5/2026 is a date that can be read two ways; write it as 2026-01-05",
  "  line 12: the source already states 10000",
  "  line 14: differs from line 13, about the same statement"
```
