# AC-CORR-011

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given the ledger, current and record C of AC-CORR-007, with C's target message_id "b.docx#3" (applied with reason
  "message_changed"), and a second record C2 in force, recorded later by the same person when a sheet was applied
  again: correction_id "x2", at "2026-12-27T10:00:00Z", verb "source_wrong", value "1000", note "per invoice", target
  as C's first target (message_id "b.docx#4", quote "The Alder contract is 10,000.")
When apply(ledger, current, [C, C2]) is called
Then both status rows have status "applied" (C's reason "message_changed", C2's None), disputes is [], o1 and o2 have
  fact value "1,000" (C's, the first of the two that agree), stated_value "10,000" and correction_id "x1", o3 is
  unchanged, and notes maps each changed observation's claim_key to "source corrected: x1"
And the observations' fact values are those that apply(ledger, current, [C2]) gives, written as values
  (a second correction that agrees changes no table)
```
