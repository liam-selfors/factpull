# AC-CTASK-007

Covers: R-CTASK-002
Kind: generated-test

```gherkin
Given a workspace w with an empty factpull.toml, and discrepancy-task's statements replaced by a stub returning
  [P, Q, R, S], each {"statement": statement_id(<its target>), "target", "claim_key": "K", "claim": "c1",
  "entity_type": "contract", "sender": "bo", "sent_at": "2026-01-07"} with a target {"kind": "statement", "source_id":
  "b.eml", "quote", "message_id", "stated_value", "entity_name", "attribute", "entity_type": None}:
  P: quote "worth 10,000", message "m2", "10,000", "Alder", "value";
  Q: quote "worth 10,000", message "m2", "10000", "Alder contract", "contract_value" (another reading of P's sentence);
  R: quote "worth 10,000", message "m2", "7", "Alder", "deposit" (the same message, another value);
  S: quote "worth 10,000", message "m3", "10,000", "Alder contract", "contract_value" (another message)
  and sP, sQ, sR, sS their statement ids
When main(["corrections", "export", "--workspace", w]) is called
Then it returns 0 and the same_sentence cells of the rows, which come in the order R, P, Q, S (by message, then name
  and attribute: R's deposit before P's value), are empty, sQ, sP and empty
```

```gherkin
Given a workspace w with an empty factpull.toml and no .factpull/ledger directory, discrepancy-task's statements replaced by a stub
  returning [P] of the scenario above, and a file e.csv in the test's temporary directory, passed by its absolute
  path, whose lines (each ending "\n") are "statement,verb,right_value,note" and sP + ",source_wrong,'=x,the cell
  says =x" (a guard typed on purpose)
When main(["corrections", "apply", e.csv, "--workspace", w]) is called
Then it returns 0 and corrections.jsonl holds one record, with value "=x"
Given instead the second line sP + ",source_wrong,=x,n"
Then it returns 1, nothing is recorded, and stderr has the line
  "  line 2: right_value =x looks changed by a spreadsheet program; format the column as text and type it again"
```
