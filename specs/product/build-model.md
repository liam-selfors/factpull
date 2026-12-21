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
target; answering SQL queries against it; a report of the decisions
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
  holding 3 rows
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
  And running that dmt with the one argument "compile" in model/, once with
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
