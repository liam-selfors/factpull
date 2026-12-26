# AC-CLINK-005

Covers: R-CLINK-003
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
And R = link(G, [D("x1", "same", "c1", "c2"), D("x2", "different", "c1", "c3")]), whose keys are "same|c1|c2|not:c3" for
  o1 and o2, "A|not:c1" for o3 and "C" for o4
When R.keep(pairs, judgments) is called with pairs [["A|not:c1", "same|c1|c2|not:c3"], ["C", "A|not:c1"]] and judgments
  {"same|c1|c2|not:c3": {"verdict": "different", "value": None}, "C": {"verdict": "different", "value": None},
  "A|not:c1": {"verdict": "same", "value": "1"}}
Then it returns ([["C", "A|not:c1"]], {"C": {"verdict": "different", "value": None}, "A|not:c1": {"verdict": "same",
  "value": "1"}}), and the lists and dict it was given are unchanged
When it is called with judgments {"same|c1|c2|not:c3": {"verdict": "same", "value": "1"}} and pairs []
Then it returns ([], <those judgments>) (a verdict "same" is kept)
When link(G, []).keep(P, J) is called with any pairs P and judgments J
Then it returns them unchanged in value
```
