---
id: comp-query-task
title: Query Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-history-store]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Query Task

## Purpose

The `factpull query` verb: runs one SQL statement against the database a
build loaded and prints the result, so a user can look at the model's
data without another tool.

## Scope

**In scope:** DuckDB targets, tab-separated output. **Out of scope:**
PostgreSQL targets (users query those with their own tools).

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

- Initial draft.
- History (2026-12-23, D8): the history file is attached as `history`; `--as-of` queries the tables as they were.
