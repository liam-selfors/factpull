# AC-CPIPE-017

Covers: R-CPIPE-009
Kind: generated-test

```gherkin
Given the source, ledger directory, stub and BUILD of AC-CPIPE-015
When BUILD("2026-12-20T10:00:00Z") is called
And led/corrections.jsonl then gets only x2 of AC-CPIPE-015 (Brook's budget corrected to 1500), and
  BUILD("2026-12-20T11:00:00Z") is called, giving result R2
And x1 (the same decision) is then added, and BUILD("2026-12-20T12:00:00Z") is called
And x1's record is appended again with action "withdrawn", and BUILD("2026-12-20T13:00:00Z") is called, giving R4
Then R4's "claim" batch rows equal R2's, but for the first_seen and last_seen cells, and in the same order
And R4's "discrepancy" and "discrepancy_observation" batch rows equal R2's, but for time cells
And R4's "project" batch rows and their provenance rows equal R2's
And R4's ledger corrections hold x2 "applied" and x1 "withdrawn"
(merge, correct, build, undo, build gives back exactly what each side had)
```
