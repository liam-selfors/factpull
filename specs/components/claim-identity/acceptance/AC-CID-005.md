# AC-CID-005

Covers: R-CID-003
Kind: generated-test

```gherkin
Given the ledger of AC-CID-003, a ledger_dir after assign(ledger, ledger_dir), and the bytes B of its claims.jsonl
When the file is cut to B minus its last 15 bytes (a build killed while writing) and assign(ledger, ledger_dir) is called
Then the result equals the first one and claims.jsonl's bytes equal B

When its second line is replaced by "{not json\n" and assign(ledger, ledger_dir) is called
Then it raises RegistryError whose message is "cannot read <path> line 2: not a claim record; restore it from a backup
  or remove the file to number the claims afresh", with <path> the file's path, and the file's bytes are unchanged

When B is written back with its first line appended again at the end and assign(ledger, ledger_dir) is called
Then it raises RegistryError whose message ends with "line 7: observation <o1's id> is registered twice"
  and the file's bytes are unchanged
```
