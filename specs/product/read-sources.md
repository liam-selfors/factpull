---
id: P-READ-SOURCES
title: Factpull Reads Every Kind of Source
status: draft
owners: [factpull]
---

# Factpull Reads Every Kind of Source

## Purpose

A user points Factpull at files, folders and database connections, and
Factpull reads structured data (databases, CSV, Excel), semi-structured
data (JSON, XML, logs) and unstructured text (plain text, Markdown, HTML,
PDF, Word, email) without a parser written for that source.

## Scope

In scope: discovering sources under paths, detecting each source's kind,
reading it into tables, trees or text with locations, hashing it so
unchanged sources are skipped on the next run. Out of scope: OCR of
scanned images; sources behind authentication other than a database
connection string.

## Capability scenarios

### CS-READ-001
Covers: P-READ-SOURCES
Kind: generated-test

```gherkin
Given a workspace whose sources folder holds customers.csv, orders.json,
  app.log and memo.md
When "factpull scan" runs in that workspace
Then it exits 0 and prints one line per source naming its source id and
  its kind: table, tree, log and text respectively
```

### CS-READ-002
Covers: P-READ-SOURCES
Kind: generated-test

```gherkin
Given a workspace that has been built once and whose sources are unchanged
When "factpull scan" runs again
Then every source is reported as unchanged
```
