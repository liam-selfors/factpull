# AC-CORR-003

Covers: R-CORR-003
Kind: generated-test

```gherkin
Given the correction ledger module
When entity_type() is called
Then it is named "correction" with fields correction_id, verb, actor, corrected_at, note, target, source_id, stated_value,
  value, status, reason, in that order; correction_id is the primary key; verb's accepted_values are VERBS and status's
  are STATUSES; note, stated_value, value and reason are nullable and the others are not
When batch([status_row(C, "applied", None)]) is called for the record C of AC-CORR-002
Then it has one row ["x1", "source_wrong", "person:liam", "2026-12-26T10:00:00Z", "per invoice", <the target as JSON
  with sorted keys>, "b.eml", "10000", "1000", "applied", None] and no provenance
```
