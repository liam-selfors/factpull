# AC-CORR-010

Covers: R-CORR-002
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one run (source "b.eml", content_hash "hb", kind "extraction", model "m",
    prompt_version "p", pass_no 1, started_at "2026-12-20T10:00:00Z") and one attribute observation of contract "Alder",
    attribute "value", value "1000", claim_id "c1"
And records, both verb "same", value None, actor "person:ann", note "n", at "2026-12-26T10:00:00Z", target {"kind":
  "link", "source_id": "b.eml", "claims": ["c1", "c2"], "labels": ["x", "y"]}: "x1", action "corrected"; and "x2",
  action "corrected", then again with action "withdrawn"
When apply(ledger, {"b.eml": "hb"}, <those records>) is called
Then its observations equal the ledger's, and statuses, notes and disputes are empty (links are claim-linker's)
And in_force(<those records>) is x1's record alone, and "same" and "different" are in VERBS
```
