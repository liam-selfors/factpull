# AC-CID-007

Covers: R-CID-004
Kind: generated-test

```gherkin
Given the ledger of AC-CID-003, a ledger_dir after assign(ledger, ledger_dir), its result R, and the bytes B of claims.jsonl
When remove(ledger_dir, {o1's id}) is called
Then it returns 1, claims.jsonl's bytes equal B without its first line, and the folder holds no file ending ".tmp"
And assign(ledger without o1, ledger_dir) returns ids equal to R.ids without o1, so o3 and o6 keep ids[o1]'s value,
  and claims.jsonl's bytes are unchanged by that call

When remove(ledger_dir, {"nope"}) is called
Then it returns 0 and the file's bytes and modification time are unchanged

When the file's second line is replaced by "{not json\n" and remove(ledger_dir, {o2's id}) is called
Then it raises RegistryError and the file's bytes are unchanged
```
