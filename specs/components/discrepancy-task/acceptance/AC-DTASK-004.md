# AC-DTASK-004

Covers: R-DTASK-003
Kind: generated-test

```gherkin
Given a workspace w whose factpull.toml sets output.duckdb_path to a DuckDB file in which the test created, in schema main:
  claim (claim_key, kind, entity_type, entity_name, subject, target_name, current_value VARCHAR, support BIGINT, runs BIGINT)
    with rows ("k1", "attribute", "decision", "Case", "material", NULL, "plastic", 2, 2) and
    ("k2", "entity", "risk", "Yellow", NULL, NULL, "true", 1, 2);
  discrepancy (discrepancy_id, kind, claim_key, status, observed_values, source_ids, suggested_check VARCHAR, opened_at TIMESTAMPTZ)
    with rows ("d1", "value_conflict", "k1", "open", "plastic / rubber", "a.vtt, b.docx", "Values differ.", 2026-12-20 10:00:00+00),
    ("d2", "unstable", "k2", "open", "true", "a.vtt", "Seen in 1 of 2 passes.", 2026-12-20 09:00:00+00) and
    ("d3", "superseded", "k1", "accepted", "plastic / rubber", "a.vtt", "Confirm.", NULL);
  observation (observation_id, source_id, message_id, location, quote VARCHAR, confidence DECIMAL(4,3)) with rows
    ("o1", "a.vtt", "a.vtt#3", "chars 0-7", "Plastic.", 0.9), ("o2", "b.docx", NULL, "chars 5-11", "rubber", 0.8) and
    ("o3", "a.vtt", "a.vtt#9", "chars 9-15", "yellow", 0.6);
  discrepancy_observation (discrepancy_id, observation_id VARCHAR) with rows ("d1", "o2"), ("d1", "o1"), ("d2", "o3") and ("d3", "o1")
And w has no .factpull/ledger directory unless stated
When main(["resolve", "d1", "--value", "plastic", "--note", "meeting is final", "--workspace", w],
  now="2026-12-20T12:00:00Z") is called
Then it returns 0 and stdout is "Recorded resolved for d1. The next build applies it.\n"
And fact-ledger read(<w>/.factpull/ledger).events is exactly
  [{"event_id": event_id("d1", "resolved", "2026-12-20T12:00:00Z"), "at": "2026-12-20T12:00:00Z", "discrepancy_id": "d1",
    "action": "resolved", "actor": default_actor(), "note": "meeting is final", "value": "plastic", "fingerprint": "plastic|rubber"}]
And event_id("d1", "resolved", "2026-12-20T12:00:00Z") is the first 16 hex characters of
  sha256("d1|resolved|2026-12-20T12:00:00Z")

Given the ledger also holds an event for "d2" with action "opened" and fingerprint "true|x"
When main(["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", w], now="2026-12-20T13:00:00Z") is called
Then it returns 0 and the last ledger event has action "accepted", actor "agent:checker", note None, value None
  and fingerprint "true|x"

When main(["resolve", "--workspace", w, "--reopen", "d2"], now="2026-12-20T14:00:00Z") is called (ID after the options)
Then it returns 0 and the last ledger event is for "d2" with action "reopened"

When main(["resolve", "d9", "--reopen", "--workspace", w]) is called
Then it returns 1, stderr is "factpull: no discrepancy d9\n", and the ledger has no new event
```
