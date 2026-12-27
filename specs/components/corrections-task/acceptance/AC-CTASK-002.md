# AC-CTASK-002

Covers: R-CTASK-002
Kind: generated-test

```gherkin
Given a workspace w with an empty factpull.toml, and discrepancy-task's statements replaced by a stub returning [B, Z, A],
  each {"statement": statement_id(<its target>), "target", "claim_key": "K", "claim", "entity_type": "contract", "sender",
    "sent_at"} with a target {"kind": "statement", "source_id", "message_id", "quote", "stated_value", "entity_name",
    "attribute", "entity_type": None}:
  B: "b.eml", "m2", "The Alder contract is\n10,000.", "10,000", "Alder", "value"; claim "c1", sender "bo", sent_at
    "2026-01-07";
  Z: "a.eml", "m1", "=cmd|calc", "-5 cm", "Zoë", "offset"; claim None, sender "-", sent_at "-";
  A: "a.eml", "m1", "Alder is 1,000.", "1,000", "Alder", "value"; claim "c1", sender "ann", sent_at "2026-01-05"
And w/.factpull/ledger/corrections.jsonl holding two correction-ledger records (action "corrected", note "n", at
  "2026-12-26T10:00:00Z"): "x1", verb "source_wrong", value "1000", actor "person:ann", target B's; and "x2", verb
  "not_a_fact", value None, actor "person:bo", target B's with quote "other"
When main(["corrections", "export", "--file", <tmp_path>/sheet.csv, "--workspace", w]) is called
Then it returns 0 and the file's bytes are b"\xef\xbb\xbf" followed by the UTF-8 bytes of, with sB, sA and sZ the three
  statement ids,
  'statement,claim,entity_type,entity,attribute,source,sender,sent_at,quote,stated_value,same_sentence,correction,verb,'
  + 'right_value,note\r\n'
  + sA + ',c1,contract,Alder,value,a.eml,ann,2026-01-05,"Alder is 1,000.","1,000",,,,,\r\n'
  + sZ + ",,contract,Zoë,offset,a.eml,-,-,'=cmd|calc,'-5 cm,,,,,\r\n"
  + sB + ',c1,contract,Alder,value,b.eml,bo,2026-01-07,"The Alder contract is 10,000.","10,000",,'
  + 'source_wrong 1000 by person:ann (x1); not_a_fact - by person:bo (x2),,,\r\n'
  (by source, message and name)
And stdout is "Wrote 3 statement(s) to <that path>. Fill in verb (source_wrong, misread or not_a_fact), right_value and
  note, then run factpull corrections apply <that path>.\n" (one line)

When the same call is made again
Then it returns 1, the file is unchanged, and stderr is "factpull: <that path> already exists; name another file\n"

When main(["corrections", "export", "--source", "a.eml", "--claim", "c1", "--workspace", w]) is called
Then stdout is the header line and A's line only, without a byte-order mark
```
