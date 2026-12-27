# AC-CLINK-001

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
And the ledger G = L([("o1", "a.eml", "c1", "A", "A"), ("o2", "b.eml", "c2", "B", "B"), ("o3", "c.eml", "c3", "A", "A"),
    ("o4", "d.eml", "c4", "C", "C")])
When link(G, <the records given>) is called, the claim keys of o1, o2, o3 and o4 are:
  with []: "A", "B", "A", "C", and statuses, notes and disputes are empty;
  with [D("x1", "same", "c2", "c1")]: "same|c1|c2", "same|c1|c2", "same|c1|c2", "C" (o3 is of the same fact as o1);
  with that and D("x2", "same", "c2", "c1", "person:bo"): the same keys;
  with [D("x1", "same", "c1", "c2"), D("x2", "same", "c2", "c4")]: "same|c1|c2|c4" for all four;
  with [D("x1", "different", "c1", "c3")]: "A|not:c3", "B", "A|not:c1", "C";
  with [D("x1", "same", "c1", "c2"), D("x2", "different", "c1", "c3")]: "same|c1|c2|not:c3", "same|c1|c2|not:c3",
    "A|not:c1", "C" (o3 is taken out of the joined fact, which is no contradiction)
And in each case every status is "applied" with reason None, G's observations and the records are unchanged, and
  disputes is []

Given an entity observation with claim_id "c9" and claim_key "E" added to G
When link is called with [D("x1", "same", "c1", "c9")]
Then its key stays "E", all keys are unchanged, and the status is "not_applied" with reason "fact_gone"
```
