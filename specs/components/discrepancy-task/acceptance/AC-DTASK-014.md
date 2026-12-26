# AC-DTASK-014

Covers: R-DTASK-006
Kind: generated-test

```gherkin
Given an empty ledger directory d and targets T(m) = {"kind": "statement", "source_id": "b.eml", "message_id": m,
  "quote": "q", "stated_value": "10,000", "entity_name": "Alder", "attribute": "value", "entity_type": None}
When R = record(d, [{"target": T("m1"), "claim_key": "K", "verb": "source_wrong", "value": "1,000", "note": "n1"},
    {"target": T("m2"), "claim_key": "K", "verb": "not_a_fact", "value": None, "note": "n2"}], actor="person:ann",
    now="2026-12-26T10:00:00Z") is called
Then corrections.jsonl holds two "corrected" records, both at "2026-12-26T10:00:00Z" by "person:ann", with values "1,000"
  and None and notes "n1" and "n2"
And R is [{"correction_id": <the first record's>, "already": False, "replaced": [], "reopened": []},
  {"correction_id": <the second's>, "already": False, "replaced": [], "reopened": []}]
When the same call is made with now "2026-12-27T10:00:00Z"
Then both dicts have already True and corrections.jsonl is unchanged

When record(d, [{"target": T("m1"), "claim_key": "K", "verb": "source_wrong", "value": "1200", "note": "n3"}],
    actor="person:ann", now="2026-12-28T10:00:00Z") is called
Then its dict's replaced is [<the first record's correction_id>], and corrections.jsonl gains that correction's
  "withdrawn" record and then the new one
When the same is done with actor "person:bo" and value "1300"
Then its replaced is [] and corrections.jsonl gains one record (only a person's own correction is replaced)

When record(<an empty directory>, [], actor="person:ann", now="2026-12-29T10:00:00Z") is called
Then it returns [] and the directory has no corrections.jsonl
```
