# AC-CLINK-004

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
And G's events are, instead, an "opened" event for discrepancy-detector discrepancy_id("value_conflict", "A") and a
  "closed" event for discrepancy_id("value_conflict", "B")
When link(G, [D("x1", "same", "c1", "c2")]) is called
Then notes is {"A": "one fact: x1"} (B has no open discrepancy)
When link(G, [D("x1", "different", "c1", "c3")]) is called
Then notes is {"A": "different facts: x1"}
When link(G, [D("x1", "same", "c1", "c2"), <x1's record with action "withdrawn">]) is called
Then notes is {"same|c1|c2": "withdrawn: x1"} and no claim key is changed
When link(G, [D("x1", "different", "c1", "c3"), <x1's record with action "withdrawn">]) is called
Then notes is {"A|not:c3": "withdrawn: x1", "A|not:c1": "withdrawn: x1"}
When link(G, [D("x1", "same", "c1", "c2"), D("x2", "same", "c2", "c4"), <x2's record with action "withdrawn">]) is
  called (a fact joined by two decisions, one of them withdrawn)
Then notes has "same|c1|c2|c4": "withdrawn: x2", and o1, o2 and o3 have "same|c1|c2" and o4 "C"
When link(G, [D("x1", "different", "c1", "c3"), D("x2", "different", "c1", "c4"), <x2's record with action
  "withdrawn">]) is called (a part with two marks, one withdrawn)
Then notes has "A|not:c3|not:c4": "withdrawn: x2" and "C|not:c1": "withdrawn: x2"
Given instead the last event for discrepancy_id("value_conflict", "A") is "resolved"
When link(G, [D("x1", "same", "c1", "c2")]) is called
Then notes is {}
```
