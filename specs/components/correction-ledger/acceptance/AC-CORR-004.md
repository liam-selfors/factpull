# AC-CORR-004

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given the ledger and current of AC-CORR-002, without ob2, with ob's value "10,000" instead
And a record C, in force: verb "source_wrong", value "1000", actor "person:liam", at "2026-12-26T10:00:00Z", note
  "per invoice", target {"kind": "statement", "source_id": "b.eml", "message_id": "m2", "quote":
  "The Alder contract is 10,000.", "stated_value": "10,000", "entity_name": "Alder", "attribute": "value",
  "entity_type": None}, correction_id "x1"
When apply(ledger, current, [C]) is called
Then C is "applied", and its observations hold a copy of ob whose fact value is "1000" and stated_value "10,000"
Given instead the target's stated_value "10000" (ob's value still "10,000")
Then C is "applied"
Given instead ob's value "1,000" (the file was fixed, written with a separator)
Then apply gives C the status "not_applied" with reason "source_now_agrees", and ob unchanged
Given instead ob's value "12,000"
Then the reason is "source_now_states 12000"
Given instead C and a second record in force for the same target by "person:mia" with value "1,000"
Then neither has the status "disputed" (their values are equal)
```
