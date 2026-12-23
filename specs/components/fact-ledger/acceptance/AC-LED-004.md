# AC-LED-004

Covers: R-LED-003
Kind: generated-test

```gherkin
Given a ledger folder written by append with runs r1 and r2, observations o1, o2 and o3 (o2 with an entity_name holding
  "Zoë"), and events e1 and e2, and the bytes of its three files
When remove(ledger_dir, {o2's id}, {e2's id}) is called
Then it returns (1, 1); observations.jsonl's bytes equal the original's without o2's line, audit.jsonl's equal the
  original's without e2's line, runs.jsonl's are unchanged, and the folder holds no file ending ".tmp"
And read(ledger_dir) returns runs r1 and r2, observations o1 and o3 and event e1

When remove(ledger_dir, {"nope"}, set()) is called
Then it returns (0, 0) and no file's modification time or bytes change

When observations.jsonl gets a last line "{broken\n" and remove(ledger_dir, {o1's id}, set()) is called
Then it raises LedgerError and every file's bytes are unchanged
```
