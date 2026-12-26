# AC-DTASK-012

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a workspace w whose DuckDB file (created by the test, schema main) has extraction_run (run_id, source_id, pass_no,
    started_at) with row ("rb", "b.eml", 1, 2026-12-20 10:00:00+00) and observation (observation_id, run_id, claim_key,
    source_id, message_id, kind, entity_type, entity_name, attribute, value, quote, claim_id) with row ("ob", "rb",
    "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract", "Alder", "value", "10,000",
    "The Alder contract is 10,000.", "c1"),
  and whose .factpull/ledger/audit.jsonl holds two events for D = discrepancy-detector discrepancy_id("value_conflict",
    "attribute|contract|alder|value"): "opened" at "2026-12-20T10:05:00Z" by "rule:detector" with fingerprint
    "1000|10000", and "resolved" at "2026-12-21T10:00:00Z" by "person:ann" with value "10000" and that fingerprint
When main(["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--actor", "person:bo",
    "--workspace", w], now="2026-12-26T10:00:00Z") is called
Then it returns 0, and audit.jsonl gains one event: {"event_id": event_id(D, "reopened", "2026-12-26T10:00:00Z"), "at":
  "2026-12-26T10:00:00Z", "discrepancy_id": D, "action": "reopened", "actor": "person:bo", "note": "corrected: <the
  recorded correction_id>", "value": None, "fingerprint": "1000|10000"}
And stdout has two lines, the second "The decision that the value is 10000 no longer counts."

Given instead the "resolved" event has value "1000"
When the same call is made
Then audit.jsonl gains no event and stdout has one line (the decision does not rest on this statement)

Given instead a third event, "reopened" at "2026-12-22T10:00:00Z", follows the first "resolved" one
When the same call is made
Then audit.jsonl gains no event
```
