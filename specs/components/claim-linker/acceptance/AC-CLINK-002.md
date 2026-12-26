# AC-CLINK-002

Covers: R-CLINK-001
Kind: generated-test

```gherkin
Given a function L(rows) that returns a Ledger (fact-ledger) with no events and, per row (id, source, claim_id, claim_key,
    raw_claim_key), one attribute observation {"observation_id": id, "run_id": "r-" + source, "claim_id", "claim_key",
    "raw_claim_key", "message_id": None, "fact": <an fp-records to_dict attribute fact of contract "Alder", attribute
    "value", value "1", evidence source_id source>}, in order, and one run per source (kind "extraction", content_hash
    "h", pass_no 1, started_at "2026-12-20T10:00:00Z")
And D(id, verb, x, y, actor="person:ann"), a correction-ledger record in force: correction_id id, at
    "2026-12-26T10:00:00Z", action "corrected", note "n", value None, target {"kind": "link", "source_id": "a.eml",
    "claims": sorted([x, y]), "labels": ["", ""]}
And the ledger M of five observations that matching joined into one claim: L([("o1", "a.eml", "c1", "K", "deadline"),
    ("o2", "b.eml", "c2", "K", "due_date"), ("o3", "c.eml", "c3", "K", "due_date"), ("o4", "d.eml", "c4", "K",
    "deadline"), ("o5", "e.eml", "c5", "K", "end")]) with one more, "o6", like o1's but without a claim_id
When link(M, [D("x1", "different", "c2", "c1")]) is called
Then o1, o4, o5 and o6 have claim_key "K|not:c2" and o2 and o3 "K|not:c1" (o3 is worded as c2 is; the others stay with
  c1, the older)

Given L([("o1", "a.eml", "c1", "K", "deadline"), ("o2", "b.eml", "c2", "K2", "due_date")]) (matching no longer joins them)
When link is called with the same decision
Then the keys are "K|not:c2" and "K2|not:c1" (the first fact keeps its key)

Given M without o6
When link is called with [D("x1", "different", "c1", "c2"), D("x2", "different", "c1", "c5")]
Then o1 and o4 have "K|not:c2|not:c5", o2 and o3 "K|not:c1" and o5 "K|not:c1|not:c2"
```
