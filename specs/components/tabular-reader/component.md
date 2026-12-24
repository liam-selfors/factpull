---
id: comp-tabular-reader
title: Tabular Reader
status: draft
owners: [factpull]
depends_on: [comp-text-decoder]
realizes: [P-READ-SOURCES]
sealed: false
---

# Tabular Reader

## Purpose

Reads CSV, TSV and Excel files into tables of text cells under a header,
whatever their delimiter, encoding or ragged rows, so the profiler sees
every tabular file the same way.

## Scope

**In scope:** delimiter detection, encodings, header handling, ragged
rows, Excel sheets and cell rendering. **Out of scope:** type inference
(table-profiler); database tables (database-reader).

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

See `interface/data/`.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Initial draft.
- Large cells: csv field size limit raised; csv errors become TableReadError (2026-12-21).
- Table.lines gives each row's line or worksheet row, for provenance (2026-12-21).
