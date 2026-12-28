# AC-DTASK-007

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a workspace w whose DuckDB file (created by the test, schema main) has a table contracts (contract_id VARCHAR,
    value VARCHAR) with row ("ALD-1", "10000"), a table notes (notes_key BIGINT, text VARCHAR) with row (1, "hi"),
    and factpull_provenance (entity, entity_key, field, source_id, location, quote VARCHAR, confidence DOUBLE) with rows
    ("contracts", "ALD-1", "value", "forecast.xlsx", "row 2, column value of sheet Sheet1", "10000", 1.0) and
    ("notes", "1", "text", "notes.csv", "line 2, column text", "hi", 1.0),
  empty tables observation (observation_id, run_id, claim_key, kind, entity_type, entity_name, attribute,
    value, source_id, message_id, location, quote VARCHAR, confidence DOUBLE) and extraction_run (run_id, source_id
    VARCHAR, pass_no BIGINT, started_at TIMESTAMP, content_hash VARCHAR), conversation (conversation_id, source_id VARCHAR) with
    row ("c1", "a.eml"), message (message_id, conversation_id, sender, sent_at, text VARCHAR) with row ("m1", "c1",
    "ann", "2026-01-05", "Alder costs 1,000 and 1,500 for phase two."), and an empty .factpull/ledger directory
When main(["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--note", "per invoice", "--workspace", w],
    now="2026-12-26T10:00:00Z") is called
Then it returns 0 without asking, and records verb "source_wrong", value "1000" and target {"kind": "cell",
  "source_id": "forecast.xlsx", "table": "contracts", "row_key": "ALD-1", "column": "value", "stated_value": "10000"},
  and stdout is 'Recorded source_wrong <its id>: contracts ALD-1 value (10000) now reads 1000. The next build applies
  it.\n'
When main(["correct", "--cell", "contracts", "ALD-9", "value", "1000", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stderr is "factpull: no cell value in row ALD-9 of contracts\n"
When main(["correct", "--cell", "notes", "1", "text", "ho", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stderr is "factpull: notes has no key column, so its rows have no lasting name; correct a table
  with a key column\n"
When main(["correct", "--cell", "contracts", "ALD-1", "value", "1000", "--misread", "--note", "x", "--workspace", w])
  is called
Then it returns 3 and stderr is "factpull: a table cell is corrected as wrong in the source: factpull correct --cell
  TABLE KEY COLUMN VALUE --note NOTE\n" (one line)

When main(["correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract", "--source", "a.eml",
    "--quote", "and 1,500 for phase two", "--note", "missed", "--workspace", w]) is called
Then it returns 0, stdout is 'Recorded missing <its id>: a.eml "and 1,500 for phase two" now reads 1500. The next
  build applies it.\n', and it records verb "missing", value "1500" and target {"kind": "missing", "source_id": "a.eml",
  "message_id": None, "quote": "and 1,500 for phase two", "entity_type": "contract", "entity_name": "Alder",
  "attribute": "phase_two_value"}
When main(["correct", "--withdraw", "nope", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stderr is "factpull: no correction nope in force\n"
```
