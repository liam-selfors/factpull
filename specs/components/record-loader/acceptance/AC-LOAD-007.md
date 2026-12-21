# AC-LOAD-007

Covers: R-LOAD-004
Kind: generated-test

```gherkin
Given a DuckDB file in a temporary directory with table main.notes
  (note_id INTEGER, body VARCHAR, amount DECIMAL(10,2), seen TIMESTAMPTZ, ok BOOLEAN, day DATE)
  and one batch for "notes" with columns ["note_id", "body", "amount", "seen", "ok", "day"],
  types ["integer", "string(64)", "decimal(10,2)", "timestamp_tz", "boolean", "date"], rows
  [["1", "say \"hi\", then\nleave", "12.50", "2025-03-01T09:30:00Z", "yes", "2025-03-01"],
   ["2", "", None, None, "no", None],
   ["3", None, "0.10", "2025-03-01 11:30:00+02:00", None, "2025-12-31"]]
  and provenance [ProvenanceRow(entity="notes", entity_key="2", field="body", source_id="s.csv",
  location="row 2, column body", quote="", confidence=1.0)]
And tempfile.tempdir set (by monkeypatch) to an empty folder X
When load("duckdb", path, "", "main", [batch]) is called
Then it returns {"notes": 3, "factpull_provenance": 1},
  main.notes read back ordered by note_id holds exactly
  (1, 'say "hi", then\nleave', Decimal('12.50'), 2025-03-01 09:30:00 UTC, True, date(2025, 3, 1)),
  (2, '', None, None, False, None) and
  (3, None, Decimal('0.10'), 2025-03-01 09:30:00 UTC, None, date(2025, 12, 31)),
  main.factpull_provenance holds exactly one row whose quote is '' (not NULL),
  and X is empty after the call
```
