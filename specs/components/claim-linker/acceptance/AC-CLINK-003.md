# AC-CLINK-003

Covers: R-CLINK-002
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
And the ledger G = L([("o1", "a.eml", "c1", "A", "A"), ("o2", "b.eml", "c2", "B", "B"), ("o3", "c.eml", "c3", "A", "A"),
    ("o4", "d.eml", "c4", "C", "C")])
When link(G, [D("x1", "same", "c1", "c2"), D("x2", "different", "c1", "c2", "person:bo"),
    D("x3", "different", "c3", "c4")]) is called
Then x1 and x2 have status "disputed" and x3 "applied", all with reason None
And the claim keys of o1 to o4 are "A|not:c4", "B", "A|not:c4", "C|not:c3" (neither x1 nor x2 applies)
And disputes is [{"claim_key": "A|not:c4", "source_id": "a.eml", "corrections": [{"correction_id": "x1", "actor":
  "person:ann", "at": "2026-12-26T10:00:00Z", "note": "n", "value": "one fact"}, {"correction_id": "x2", "actor":
  "person:bo", "at": "2026-12-26T10:00:00Z", "note": "n", "value": "different facts"}]}]

When link(G, [D("x1", "same", "c1", "c2"), D("x2", "same", "c2", "c4"), D("x3", "different", "c1", "c4")]) is called
Then all three are "disputed" (c1 and c4 are one fact through c2), the keys are "A", "B", "A", "C", and disputes has one
  entry, whose corrections are x1, x2 and x3 in that order

When link(G, [D("x1", "same", "c1", "c2"), <x1's record with action "withdrawn">, D("x2", "different", "c1", "c2")]) is
  called
Then statuses are correction-ledger status_row(<x1's first record>, "withdrawn", None) and status_row(<x2's record>,
  "applied", None), and disputes is []
```
