---
id: comp-history-store
title: History Store
status: draft
owners: [factpull]
depends_on: []
realizes: [P-BUILD-MODEL]
sealed: false
---

# History Store

## Purpose

Keeps an append-only history of the model's tables beside the current database: after each successful build it records a version of every row that changed, with a durable key, when it was recorded, when a source stated it and why it changed, and it opens that history as of any moment for queries. It refuses a history it cannot read or that a newer Factpull wrote, and never leaves a half-written one.

## Scope

**In scope:** the history file (DuckDB) or schema (PostgreSQL), checking it before a build, recording a build, integrity checks, the helper views and macros, and a read-only session of the tables as of a moment. **Out of scope:** the current tables (record-loader), deciding when to record (build-task), erasing data.

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

The history store, see the interface.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- History beside the current database, D8 (2026-12-23).
