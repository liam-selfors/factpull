---
id: comp-table-ingest
title: Table Ingest
status: draft
owners: [factpull]
depends_on: [comp-fp-records, comp-tabular-reader, comp-tree-reader, comp-tree-flattener, comp-log-reader, comp-table-profiler, comp-record-loader, comp-fact-ledger, comp-discrepancy-detector]
realizes: [P-READ-SOURCES, P-BUILD-MODEL]
sealed: false
---

# Table Ingest

## Purpose

Reads a build's table, tree and log sources into tables, profiles them with unique names and finds the relationships between them, and turns the tables and the model's entity types into the row batches, with lazy provenance, that a build loads.

## Scope

**In scope:** steps 3 and 4 of a build, and the rows and provenance of table entities. **Out of scope:** classifying sources, the model itself (table-modeler), conversations and parties.

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

None.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Split out of build-task, unchanged in behavior (2026-12-23).
