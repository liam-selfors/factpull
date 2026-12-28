# AC-DTASK-018

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given the workspace w of AC-DTASK-007: a DuckDB file with contracts, notes and factpull_provenance tables (provenance
    naming sources "forecast.xlsx" and "notes.csv"), empty tables observation (observation_id, run_id, claim_key, kind, entity_type, entity_name, attribute,
    value, source_id, message_id, location, quote VARCHAR, confidence DOUBLE) and extraction_run (run_id, source_id
    VARCHAR, pass_no BIGINT, started_at TIMESTAMP, content_hash VARCHAR), conversation
    (conversation_id, source_id VARCHAR) with row ("c1", "a.eml"), message (message_id, conversation_id, sender,
    sent_at, text VARCHAR) with rows ("m1", "c1", "ann", "2026-01-05", "Alder costs 1,000 and 1,500 for phase two.")
    and ("m2", "c1", "bo", "2026-01-07", "Thanks."), and an empty .factpull/ledger directory
And A = ["correct", "--missing", "Alder", "phase_two_value", "1500", "--type", "contract", "--note", "x",
  "--workspace", w]
When main(A + ["--source", "forecast.xlsx", "--quote", "1500"]) is called
Then it returns 1 and stderr is "factpull: forecast.xlsx is a table; correct a cell of it with factpull correct
  --cell TABLE KEY COLUMN VALUE\n" (one line)
When main(A + ["--source", "b.eml", "--quote", "1500"]) is called
Then it returns 1 and stderr is "factpull: b.eml is not a source of the last build; --missing takes mail, chat, a
  transcript or a document\n" (one line)
When main(A + ["--source", "a.eml", "--message", "m9", "--quote", "1,500"]) is called
Then it returns 1 and stderr is "factpull: no message m9 in a.eml\n"
When main(A + ["--source", "a.eml", "--message", "m2", "--quote", "1,500 for phase two"]) is called
Then it returns 1 and stderr is 'factpull: a.eml doesn\'t contain "1,500 for phase two"; quote its own words\n'
When main(A + ["--source", "a.eml", "--quote", "1,500 for PHASE  two"]) is called (no --message)
Then it returns 0 and records verb "missing" with target quote "1,500 for PHASE  two" and message_id None
When main(A + ["--source", "a.eml", "--message", "m1", "--quote", "and 1,500 for phase\ntwo"]) is called
Then it returns 0 and records a target with message_id "m1"
And after each call that returned 1, .factpull/ledger holds no record from it
Given a second workspace like w whose DuckDB file has no conversation table
When main(A + ["--source", "a.eml", "--quote", "1500"]) is called there
Then it returns 1 and stderr is the "a.eml is not a source of the last build" line above
```
