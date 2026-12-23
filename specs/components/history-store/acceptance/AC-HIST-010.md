# AC-HIST-010

Covers: R-HIST-008
Kind: generated-test

```gherkin
Given a real PostgreSQL server the test starts and stops itself, exactly as AC-LOAD-011 of record-loader states
  (initdb and pg_ctl found with shutil.which or under /usr/lib/postgresql/*/bin/, the test failing rather than skipping
  when they are missing, psycopg not faked, LC_ALL=C, stopped with -m immediate and its directory removed even on
  failure), its URL url, and in schema public the tables customers (customer_id text PRIMARY KEY, name text, city text)
  holding ("c1", "Ada", "Oslo") and ("c2", "Bo", "Rome"), fact (fact_id text) holding ("f1"), and mine (x integer)
  holding (7), and a model file listing customers (primary_key ["customer_id"]) and fact
When record("postgres", "", url, model, b) is called, with b as in AC-HIST-002
Then it returns location "postgres:factpull_history", build_id 1, versions 2; the schema factpull_history holds the
  tables history_meta, build_log, schema_log, gap_log, table_state, row_state and customers, and the view
  customers_periods, and no table fact; public.customers, public.fact and public.mine hold the same rows as before
And check("postgres", "", url) returns {"format": 1, "builds": 1}

When c1's city becomes "Bergen" and c2 is deleted in public.customers, and record is called with built_at
  2026-12-03 10:00 UTC
Then it returns versions 1 and deleted 1, and factpull_history.customers_periods holds c1's first version with
  recorded_to 2026-12-03 10:00 UTC

When open_as_of("postgres", "", url, 2026-12-02 12:00 UTC) is called
Then on its connection, select row_key, city from customers order by 1 returns ("c1", "Oslo") and ("c2", "Rome"),
  and select * from fact raises a psycopg error

When factpull_history.history_meta's format row is set to "2" and record is called
Then it raises HistoryError whose message starts "the history postgres:factpull_history has format 2, newer than this
  Factpull reads (1)", and build_log still holds 2 rows

When the format row is set back to "1", public.customers gets the row ("c3", "Cy", NULL), and record is called with an
  on_table callback that raises RuntimeError("stop")
Then it raises HistoryError containing "stop", and build_log, customers and row_state in factpull_history hold the
  same rows as before the call
```
