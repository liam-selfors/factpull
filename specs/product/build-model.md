---
id: P-BUILD-MODEL
title: Factpull Builds a Working Data Model
status: draft
owners: [factpull]
---

# Factpull Builds a Working Data Model

## Purpose

From the facts it pulled, Factpull infers a data model (entity types,
fields with logical types, primary keys and relationships), writes it as
a dmt project, has dmt validate and deploy it, loads the records and
checks them with dmt's integrity tests. The user gets a database they can
query and a model they can keep evolving with dmt.

## Scope

In scope: inferring the logical model; writing dmt model files,
`dmt_project.yml` and `profiles.yml`; running `dmt compile`, `plan`,
`apply` and `test`; loading records and the provenance table into the
target; answering SQL queries against it, also as it was at an earlier moment, from an append-only history kept beside it; a report of the decisions
made in a week and the action items still open, with evidence and open
discrepancies; a review list of low-confidence facts. Out of scope: transformations after load (dbt's job).

## Capability scenarios

### CS-MODEL-001
Covers: P-BUILD-MODEL
Kind: generated-test

```gherkin
Given a workspace with customers.csv (customer_id, name, email) and
  orders.csv (order_id, customer_id, total) where every orders.customer_id
  appears in customers.customer_id, the model provider "none", and the
  target "duckdb" with duckdb_path "factpull.duckdb" in the workspace
  And the real dmt command, found as in CS-MODEL-003, with no fake dmt
When "factpull build" runs
Then it exits 0, and model/models/factpull.yml, read with yaml.safe_load,
  has entities customers and orders in its "entities" list, orders having
  one "foreign_keys" item with columns ["customer_id"], references
  "ref('customers')" and referenced_columns ["customer_id"]
  And running that dmt with the one argument "test" in model/ exits 0 and
  prints "0 failed, 0 errored"
```

### CS-MODEL-002
Covers: P-BUILD-MODEL
Kind: generated-test

```gherkin
Given a workspace that "factpull build" has built from customers.csv
  holding 3 rows, with the model provider "none", the target "duckdb" and
  the real dmt command, found as in CS-MODEL-003, with no fake dmt
When "factpull query 'select count(*) from customers'" runs
Then it prints 3
```

### CS-MODEL-003
Covers: P-BUILD-MODEL
Kind: generated-test

```gherkin
Given the real dmt command, the file "dmt" in the folder of the running
  Python interpreter (os.path.dirname(sys.executable), links not resolved),
  named by FACTPULL_DMT; when it is missing the test fails, it is not
  skipped, and no fake dmt is written
  And a workspace with customers.csv (customer_id, name), the model
  provider "none", the target "postgres" and a postgres_url whose host is
  127.0.0.1, whose port is one the test bound and closed again, so nothing
  listens there, and whose password, percent-encoded in the URL, holds an
  apostrophe, a double quote, a backslash, "#", ":" and "{{ x }}"
When "factpull build" runs
Then it exits 1, its stderr has "factpull: dmt plan failed" and not
  "dmt compile failed": the real dmt accepted the project and stopped only
  at the connection
  And a failed first build leaves no model/ (the project is put back to
  none), so the test writes the same project again with dmt-writer's
  write_project, for the model of customers.csv and the same target and URL;
  running that dmt with the one argument "compile" in model/, once with
  FACTPULL_PG_PASSWORD set to the password and once without the variable,
  exits 0 both times
```

### CS-MODEL-004
Covers: P-BUILD-MODEL
Kind: generated-test

```gherkin
Given the real dmt command, found as in CS-MODEL-003, with no fake dmt
  And the environment variable FACTPULL_TEST_SECRET set to "leaked-value-123"
  And a workspace with the model provider "none", the target "duckdb" with
  duckdb_path "factpull.duckdb" in the workspace, and two sources:
  "t.csv", whose header row, written with csv.writer, is "id",
  "{{ env_var('FACTPULL_TEST_SECRET') }}", "{% if x %}" and "{# note #}",
  with one row "1", "a", "b", "c";
  and "{{ 7*7 }}.csv" with the header "k" and the row "1"
When "factpull build" runs
Then it exits 0, and in the DuckDB file the comments of table t's four
  columns, in order (duckdb_columns(), column "comment", by column_index), are 'From column "' + <that header> + '".'
  exactly, and the comment of one table (duckdb_tables(), column "comment") contains "{{ 7*7 }}.csv"
  And after running that dmt in model/ with the arguments "erd", "export",
  "--format", "mermaid", "--out", <workspace>/erd.mmd, which exits 0, no file under the
  workspace, read as bytes, contains b"leaked-value-123"
```

### CS-MODEL-005
Covers: P-BUILD-MODEL
Kind: generated-test

```gherkin
Given the real dmt command, found as in CS-MODEL-003, with no fake dmt
  And a real PostgreSQL server the test starts and stops itself: "initdb" and "pg_ctl" found with
  shutil.which, or else as glob matches of /usr/lib/postgresql/*/bin/; when neither finds them the
  test fails, it is not skipped, and psycopg is not faked. The cluster is made with
  initdb -D <dir> -U factpull -A trust -E UTF8 --no-sync, in a directory from tempfile.mkdtemp(dir="/tmp"),
  and started with pg_ctl -w and the options "-h 127.0.0.1 -p <a free port> -k <that directory> -F",
  both with LC_ALL=C in their environment (without it the macOS server does not start);
  it is stopped with -m immediate and its directory removed even when the test fails
  And a workspace with the model provider "none", the target "postgres" on that server's database
  "postgres", accounts.csv ("account_id,zone_id\n1,5\n2,6\n") and zones.csv ("zone_id,label\n5,abc\n6,def\n")
When "factpull build" runs, a table public.mine (x integer) holding (7) is created by the test,
  and "factpull build --force" runs
Then both exit 0 with no "Emptied" on stdout, accounts holds 2 rows and zones holds (5, 'abc') and (6, 'def'),
  and factpull_provenance holds 8 rows

When zones.csv is rewritten as "zone_id,label\n5,10\n6,20\n" and "factpull build" runs
Then it exits 0, stdout has a line starting "Emptied 2 table(s) " that names accounts and zones,
  zones holds (5, 10) and (6, 20), accounts holds 2 rows, and public.mine holds (7)

When a view public.v (select label from public.zones) is created, zones.csv is rewritten as
  "zone_id,label\n5,abc\n6,def\n" and "factpull build" runs
Then it exits 1, the last line of stderr is
  "factpull: the tables are empty until the next successful build", and zones holds no row

When the view is dropped and "factpull build" runs
Then it exits 0, zones holds (5, 'abc') and (6, 'def'), and public.mine holds (7)
```

### CS-MODEL-006
Covers: P-BUILD-MODEL
Kind: generated-test

```gherkin
Given the real dmt and a real PostgreSQL server, found, started and stopped as in CS-MODEL-005,
  and for each shape below a new workspace with the model provider "none" and the target "postgres"
  on a database the test creates for it
When the shape's first sources are built with "factpull build", a table public.mine (x integer)
  holding (7) is created, the sources are rewritten as the shape's second ones, and "factpull build" runs once:
  | new column, no blanks | t.csv "id,name\n1,a\n2,b\n"                  | t.csv "id,name,city\n1,a,Oslo\n2,b,Rome\n" |
  | generated key needed  | t.csv "id,name\n1,a\n2,b\n"                  | t.csv "id,name\n1,a\n1,b\n"                 |
  | renamed column        | t.csv "id,v\n1,abc\n"                         | t.csv "id,w\n1,abc\n"                       |
  | new relationship      | orders.csv "order_id,cust\n10,1\n", customers.csv "customer_id,name\n1,a\n" | orders.csv "order_id,customer_id\n10,1\n", the same customers.csv |
Then the first build and the second each exit 0, the second's stdout has a line starting
  "Emptied " and containing " to apply the new model: ", the rewritten table holds one row
  per data line of its rewritten source, with that line's values, and public.mine still holds (7)
```

### CS-MODEL-007
Covers: P-BUILD-MODEL
Kind: generated-test

```gherkin
Given a workspace with customers.csv (customer_id, city) holding the rows 1,Oslo and 2,Rome, the model provider "none",
  the target "duckdb", and the real dmt command, found as in CS-MODEL-003, with no fake dmt
When "factpull build" runs, then customers.csv's first row becomes 1,Bergen and its second row is removed, and
  "factpull build" runs again
Then both builds exit 0, and each prints a last line starting "History: "
  And "factpull query 'select city from customers' --no-header" prints "Bergen"
  And "factpull query 'select city from customers order by city' --no-header --as-of <a moment between the two
  builds, as an ISO 8601 date and time with an offset>" prints "Oslo" and "Rome", one per line
  And "factpull query 'select count(*) from history.customers_periods where deleted' --no-header" prints "1"
```
