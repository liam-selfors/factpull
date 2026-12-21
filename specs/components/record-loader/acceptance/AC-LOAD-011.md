# AC-LOAD-011

Covers: R-LOAD-006
Kind: generated-test

```gherkin
Given a real PostgreSQL server the test starts and stops itself: "initdb" and "pg_ctl" found with
  shutil.which, or else as glob matches of /usr/lib/postgresql/*/bin/; when neither finds them the
  test fails, it is not skipped, and psycopg is not faked. The cluster is made with
  initdb -D <dir> -U factpull -A trust -E UTF8 --no-sync, in a directory from tempfile.mkdtemp(dir="/tmp")
  (a socket path must be short), and started with pg_ctl -w and the options
  "-h 127.0.0.1 -p <a free port> -k <that directory> -F", both with LC_ALL=C in their environment
  (without it the macOS server does not start); it is stopped with -m immediate and its
  directory removed even when the test fails
  And tables public.accounts (account_id INTEGER PRIMARY KEY, zone_id INTEGER, CONSTRAINT fk_zone
  FOREIGN KEY to zones) and public.zones (zone_id INTEGER PRIMARY KEY, parent_id INTEGER, CONSTRAINT
  fk_parent FOREIGN KEY to zones, main_account INTEGER, CONSTRAINT fk_main FOREIGN KEY to accounts),
  and a table public.mine (x INTEGER) holding (7), made by a person
  And batches, in this order: "accounts" with rows [["1", "2"], ["2", "1"]] and "zones" with rows
  [["1", "2", "2"], ["2", None, "1"]], all types "integer", each with one ProvenanceRow
When load("postgres", "", url, "public", batches) is called twice in a row
Then each call returns {"accounts": 2, "zones": 2, "factpull_provenance": 2}, the tables hold exactly
  those rows, factpull_provenance holds 2 rows, public.mine still holds (7), and every
  foreign key in pg_constraint has condeferrable false

When load is called with zones' first row changed to ["1", "9", "2"] (there is no zone 9)
Then it raises LoadError, and accounts, zones and factpull_provenance hold the same rows as before

When a table notes.remark (zone_id INTEGER, CONSTRAINT fk_remark FOREIGN KEY to public.zones) holding
  (1) is created in a new schema notes, and load is called with the first batches
Then it raises LoadError whose message is "table notes.remark refers to public.zones (foreign key
  fk_remark), and a build replaces every row of that table; drop the foreign key and build again."
  on one line, and notes.remark, accounts and zones hold the same rows as before
```
