---
id: comp-corrections-task
title: Corrections Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-correction-ledger, comp-discrepancy-task, comp-tabular-reader]
realizes: [P-PULL-FACTS]
sealed: false
---

# Corrections Task

## Purpose

The `corrections` verb: many corrections at once, through a spreadsheet.
`export` writes a CSV sheet with one row per statement and empty columns
for what is wrong with it; `apply` checks a filled-in sheet against the
statements of the last build and records its corrections, all or none.

## Scope

**In scope:** the sheet's columns and encoding, which rows count as filled
in, checking every row before anything is recorded, what is printed.
**Out of scope:** finding statements and recording corrections
(`discrepancy-task`), applying them to a build (`correction-ledger`),
table cells and facts that were not extracted (`factpull correct --cell`
and `--missing`), Excel workbooks, undoing (`factpull correct
--withdraw`).

## Definitions

- **Sheet** — a CSV file with the columns of `COLUMNS`, one row per
  statement.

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

- Initial draft, D23 (2026-12-26).
