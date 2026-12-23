# AC-CID-004

Covers: R-CID-002
Kind: generated-test

```gherkin
Given the ledger of AC-CID-003 and two empty ledger_dirs d1 and d2
When assign(ledger, d1) and assign(ledger, d2) are called
Then the two results are equal and the two claims.jsonl files have the same bytes

When assign(ledger, d1) is called again
Then it returns the same result and claims.jsonl's bytes and modification time are unchanged

Given that ledger with a run r4 of "s" added after r3, holding o7 entity decision "jog-dial for volume level" (start 0, end 30)
When assign(<that ledger>, d1) is called
Then the first 6 lines of claims.jsonl are unchanged, ids of o1 to o6 are unchanged, and ids[o7] == ids[o1]
```
