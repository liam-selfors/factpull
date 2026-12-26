# AC-CORR-001

Covers: R-CORR-001
Kind: generated-test

```gherkin
Given a target T = {"kind": "statement", "source_id": "b.eml", "claim_id": "c1", "message_id": "m2",
  "stated_value": "10000", "quote": "The Alder contract is 10,000."}
Then correction_id(T, "source_wrong", "1000", "person:liam") is the first 16 hex characters of the SHA-256 of
  "correction|" + json.dumps([T, "source_wrong", "1000", "person:liam"], sort_keys=True, ensure_ascii=False)
And it differs from correction_id(T, "source_wrong", "1000", "person:ann")

Given an empty directory d
When read(d) is called
Then it returns [] and d has no corrections.jsonl
When append(d, [R1]) is called with R1 = {"correction_id": "x1", "at": "2026-12-26T10:00:00Z", "action": "corrected",
  "actor": "person:liam", "note": "per invoice", "verb": "source_wrong", "target": T, "value": "1000"}
Then corrections.jsonl holds exactly json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n" and read(d) returns [R1]
When append(d, [W1]) is called with W1 = R1 but action "withdrawn" and at "2026-12-26T11:00:00Z"
Then in_force(read(d)) is []
When append(d, [R2]) is called with R2 = R1 but at "2026-12-26T12:00:00Z"
Then in_force(read(d)) is [R2]

Given corrections.jsonl with a second line "[1, 2]"
When read(d) is called
Then it raises CorrectionError whose message names corrections.jsonl and line 2
```
