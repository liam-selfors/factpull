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
  appears in customers.customer_id
When "factpull build" runs with the default DuckDB target
Then it exits 0, model/models/factpull.yml declares entities customers and orders
  with a foreign key from orders.customer_id to customers, and "dmt test" in
  model/ reports 0 failed tests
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
