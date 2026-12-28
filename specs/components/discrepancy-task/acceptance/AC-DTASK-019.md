# AC-DTASK-019

Covers: R-DTASK-001
Kind: generated-test

```gherkin
Given a workspace w with an empty .factpull/ledger directory and a DuckDB file (created by the test, schema main) with
    contracts (contract_id, value VARCHAR) with row ("ALD-1", "12000"), factpull_provenance (entity, entity_key,
    field, source_id, location, quote VARCHAR, confidence DOUBLE) with row ("contracts", "ALD-1", "value", "c.csv",
    "row 2, column value", "12000", 1.0), conversation (conversation_id, source_id VARCHAR) with row ("c1", "a.eml"),
    message (message_id, conversation_id, sender, sent_at, text VARCHAR) with row ("m1", "c1", "ann", "2026-01-05",
    "-- and then --see the invoice: -500 for Alder"), and empty tables observation (observation_id, run_id, claim_key,
    kind, entity_type, entity_name, attribute, value, source_id, message_id, location, quote VARCHAR, confidence DOUBLE)
    and extraction_run (run_id, source_id VARCHAR, pass_no BIGINT, started_at TIMESTAMP, content_hash VARCHAR)
And CELL is the stderr line "factpull: a table cell is corrected as wrong in the source: factpull correct --cell
  TABLE KEY COLUMN VALUE --note NOTE\n" (one line)
When main(["correct", "--cell", "contracts", "ALD-1", "value", "--not-a-fact", "--note", "x", "--workspace", w]) and
  the same with "--misread" in place of "--not-a-fact" are called
Then each returns 3 with stderr CELL
When each of these is called with "--workspace", w, it returns 3 with the correct usage line:
  ["correct", "--cell", "contracts", "ALD-1", "value", "--not-a-fct", "--note", "x"];
  ["correct", "--cell", "contracts", "ALD-1", "value", "--source-wrong", "--note", "x"] (no VALUE);
  ["correct", "--cell", "contracts", "ALD-1", "value", "5", "--note", "--source-wrong"];
  M + ["--quote", ""], M + ["--quote", "   "] and M + ["--quote", "--see"], where M is ["correct", "--missing", "Alder",
  "x", "1", "--type", "contract", "--source", "a.eml", "--note", "n"]
When main(["resolve", "d1", "--value", "--accept", "--workspace", w]) is called
Then it returns 3 with the resolve usage line
And after every call above, .factpull/ledger holds no correction or audit record
When M + ["--quote", q] is called for q in "--see the invoice", "-- and then" and "--"
Then each returns 0 and records a missing target whose quote is q
When main(["correct", "--cell", "contracts", "ALD-1", "value", "-500", "--note", "x", "--workspace", w]) is called
Then it returns 0 and records value "-500"
```
