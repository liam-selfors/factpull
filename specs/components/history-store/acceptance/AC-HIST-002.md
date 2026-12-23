# AC-HIST-002

Covers: R-HIST-002 R-HIST-003 R-HIST-005
Kind: generated-test

```gherkin
Given the fixture: a temporary directory d; a DuckDB file d/"cur.duckdb" with, in schema main,
  customers (customer_id VARCHAR, name VARCHAR, city VARCHAR) holding ("c1", "Ada", "Oslo") and ("c2", "Bo", "Rome");
  lines (lines_key BIGINT, sku VARCHAR, qty BIGINT) holding (1, "A", 2), (2, "A", 2) and (3, "B", 1);
  pairs (a VARCHAR, b VARCHAR, note VARCHAR) holding ("x", "1", "n");
  entity (entity_key BIGINT, entity_type VARCHAR, name VARCHAR, participant_id VARCHAR) holding
  (1, "decision", "Ship Friday", NULL) and (2, "person", "Ada", NULL);
  decision (entity_key BIGINT, name VARCHAR, owner VARCHAR) holding (1, "Ship Friday", "Ada");
  claim (claim_key VARCHAR, kind VARCHAR, entity_name VARCHAR, current_value VARCHAR, support BIGINT, runs BIGINT,
  first_seen TIMESTAMPTZ, last_seen TIMESTAMPTZ, claim_id VARCHAR) holding
  ("k1", "attribute", "LCD", "small", 2, 1, T, T, "id1") with T = 2026-12-01 09:00 UTC;
  claim_value (claim_key VARCHAR, value VARCHAR, observations BIGINT, first_seen TIMESTAMPTZ, last_seen TIMESTAMPTZ)
  holding ("k1", "small", 2, T, T); and fact (fact_id VARCHAR, kind VARCHAR) holding ("f1", "entity");
  and d/"factpull.yml" written with yaml.safe_dump as {"entities": [...]}, one entry per table in that order, each with
  "name", "columns" (each {"name", "type", "description"}: description "Row number in the source, from 1." for
  lines_key, "x" for every other column), "primary_key" (customers ["customer_id"], lines ["lines_key"], pairs
  ["a", "b"], entity and decision ["entity_key"], claim ["claim_key"], claim_value ["claim_key", "value"], fact
  ["fact_id"]) and "foreign_keys" [], types as the column types in lowercase;
  and b = BuildInfo(built_at=2026-12-02 10:00 UTC, factpull="0.1.0a6", config_sha256="c1",
  table_sources_changed=True, other_sources_changed=True, ledger_runs=1, ledger_events=0,
  table_entities=["customers", "lines", "pairs"], previous_history=None)
When record("duckdb", d/"cur.duckdb", "", d/"factpull.yml", b) is called
Then it returns location d/"cur.history.duckdb", build_id 1, versions 11, deleted 0, tables ["claim", "claim_value",
  "customers", "decision", "entity", "lines", "pairs"], causes ["initial"], and the file exists and d/"cur.history.duckdb.tmp"
  does not
And, read with duckdb, history_meta holds ("format", "1") and ("created_by", "0.1.0a6"), build_log holds one row with
  build_id 1, causes "initial", versions 11, deleted 0, and there is no history table fact
And the row_key values are: customers "c1" and "c2"; pairs "[\"x\", \"1\"]"; entity "decision|ship friday" and
  "person|ada"; decision "decision|ship friday"; claim "id1"; claim_value "id1|small"; lines md5("A|2") + "#1",
  md5("A|2") + "#2" and md5("B|1") + "#1" (lowercase hex MD5 of the UTF-8 text)
And the history table lines has no column lines_key, entity and decision have no column entity_key, claim has no column
  support, runs, first_seen or last_seen, claim_value none of observations, first_seen, last_seen; every version has
  cause "initial", build_id 1, recorded_from 2026-12-02 10:00 UTC, deleted false
And customers' version c1 has row_hash md5("c1|Ada|Oslo"), and decision's has row_hash md5("Ship Friday|Ada")
And select * from customers_as_of(TIMESTAMPTZ '2026-12-03 00:00+00'), run on a connection to the history file,
  returns 2 rows, and customers_periods has a column recorded_to that is null in both

When the current file's claim row gets support 5 and last_seen 2026-12-02, and record is called with b changed to
  built_at 2026-12-03 10:00 UTC, table_sources_changed False, other_sources_changed False
Then it returns build_id 2, versions 0, deleted 0, tables [], causes ["rebuild"], and build_log holds 2 rows
```
