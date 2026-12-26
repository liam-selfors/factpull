# AC-CTASK-003

Covers: R-CTASK-003
Kind: generated-test

```gherkin
Given a workspace w with an empty factpull.toml, and discrepancy-task's statements replaced by a stub returning [B, A],
  each {"statement": statement_id(<its target>), "target", "claim_key": "K", "claim": "c1", "entity_type": "contract",
    "sender": "-", "sent_at": "-"} with a target {"kind": "statement", "source_id", "message_id", "quote",
    "stated_value", "entity_name": "Alder", "attribute": "owner", "entity_type": None}:
  B: "b.eml", "m2", "Alder is owned by Bo.", "Bo"; A: "a.eml", "m1", "Alder: Al", "Al"; sB and sA their statement ids
And each of these files (rows joined by "\r\n"):
  1. in UTF-8 with a byte-order mark: "statement,sent_at,verb,right_value,note", sA + ",1/5/2026,,,",
     sB + ",1/7/2026,Source wrong,Zoë,per invoice";
  2. the same in cp1252, with ";" in place of ",";
  3. in UTF-16 with a byte-order mark, with a tab in place of ","
When main(["corrections", "apply", <the file>, "--actor", "person:ann", "--workspace", w], now="2026-12-26T10:00:00Z") is
  called for each, starting from an empty ledger directory each time
Then each returns 0, and corrections.jsonl holds one record, verb "source_wrong", value "Zoë", note "per invoice", actor
  "person:ann", at "2026-12-26T10:00:00Z" and B's target

Given a file with the columns "Note", "VERB", "statement", "right_value" in that order and the one row
  "x", "not-a-fact", sB, ""
When apply is called on it
Then one record is added, with verb "not_a_fact" and value None

Given the ledger holds a correction in force of A by "person:ann", and a file with the header and only B's row, not filled
  in
When apply is called on it with "--actor", "person:ann"
Then it returns 0, corrections.jsonl is unchanged (a removed or empty row undoes nothing), and stdout is
  "Recorded 0 correction(s); 0 already recorded, 0 stale skipped, 1 row(s) not filled in.\n"

Given a file whose header has no "note" column
When apply is called on it
Then it returns 1 and stderr is "factpull: <the file> has no column note; export a sheet with factpull corrections export\n"
```
