# AC-DTASK-010

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a workspace w whose .factpull/ledger/runs.jsonl (fact-ledger form; kind "extraction", model "m", prompt_version "p")
    holds runs r1 and r2 for "b.eml" (content_hash "h10", pass_no 1 and 2, started_at "2026-12-20T10:00:00Z") and
    r3 and r4 for "b.eml" (content_hash "h12", pass_no 1 and 2, started_at "2026-12-21T10:00:00Z"),
  whose .factpull/state.json is {"b.eml": "h10"} (the file went back to its earlier version),
  and whose DuckDB file (created by the test, schema main) has the extraction_run rows of those runs, a message table
    with row ("m2", "bo", "2026-01-07"), and observation rows (kind "attribute", source_id "b.eml", message_id "m2",
    claim_key "K", listed as (observation_id, run_id, claim_id, entity_type, entity_name, attribute, value, quote)):
    ("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
    ("p2", "r2", "c2", "project", "alder", "Value", "10000", "worth 10,000"),
    ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000")
When main(["correct", "Alder", "value", "1000", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 0 and records one correction whose target is {"kind": "statement", "source_id": "b.eml",
  "message_id": "m2", "quote": "worth 10,000", "stated_value": "10,000", "entity_name": "Alder", "attribute": "value",
  "entity_type": None} (p1 and p2 are one statement, read by two passes; q1's run is not current)

Given instead p2's entity_type is "contract", and the observation row ("p3", "r1", "c3", "person", "Alder", "value",
  "10,000", "worth 10,000") is added (the same pass found a person named Alder in that sentence)
When the same call is made
Then it returns 1, records nothing, and stdout lists p1 and p3 on two lines, then "Name one: factpull correct --id p1 ..."
When main(["correct", "--id", "p3", "1000", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then the recorded target's entity_type is "person"

Given the first database, the first correction recorded, and an observation row ("p4", "r2", "c4", "contract",
  "Alder contract", "contract_value", "10,000", "worth 10,000"), p1's and p2's rows given value "1000",
  stated_value "10,000" and correction_id <that correction's id> (as a build leaves them), and empty discrepancy,
  discrepancy_observation and claim tables with the columns the ledger model gives them
When main(["discrepancies", "--workspace", w]) is called
Then stdout has a line '<that id>/p4  uncovered_reading  open  contract "Alder contract" contract_value', a check line
  that contains 'factpull correct --id p4 1000 --source-wrong --note "x"', and ends with "1 discrepancy"
```
