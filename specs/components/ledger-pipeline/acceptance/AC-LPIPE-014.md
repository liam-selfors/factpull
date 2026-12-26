# AC-LPIPE-014

Covers: R-LPIPE-008
Kind: generated-test

```gherkin
Given fact dicts (fp-records to_dict form, evidence location start 0 end 1, confidence 0.9) a1: attribute contract "Alder"
    attribute "value" value "1000", source "a.eml"; b1: attribute contract "Alder contract" attribute "amount" value
    "10000", source "b.eml"; each its source's one pass-1 extraction, and an empty ledger directory d
And link(N, J), a function of a ledger returning an object whose observations are the ledger's with claim_key "M",
  statuses [S], S = {"correction_id": "x1", "status": "applied"}, notes N, disputes [], and keep(pairs, judgments) ([], J)
When record_and_detect(<both>, {"a.eml": "h1", "b.eml": "h2"}, ledger_dir=d, model_name="m",
    now="2026-12-26T10:00:00Z", link=link({}, {})) is called
Then the claim batch has one row, claim_key "M", whose group_id is a1's claim ID, its value_conflict is open, fact_claims
  is [["M"], ["M"]], corrections is [S], and d's observations.jsonl holds the claim keys of a1 and b1

When it is called with now "2026-12-26T11:00:00Z" and link=link({}, {"M": {"verdict": "same", "value": "1000"}})
Then M's current_value is "1000" and the ledger's last event is "closed"

Given a new ledger directory after the first call
When it is called with now "2026-12-26T12:00:00Z" and a function that leaves the claim keys as they are, with notes
  {"M": "withdrawn: x1"} and judgments {}
Then the claim batch has two rows, each group_id its own claim ID, and the ledger's last event is "closed" with note
  "withdrawn: x1"
```
