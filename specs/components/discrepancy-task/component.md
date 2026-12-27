---
id: comp-discrepancy-task
title: Discrepancy Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-fact-ledger, comp-correction-ledger, comp-discrepancy-detector]
realizes: [P-PULL-FACTS]
sealed: false
---

# Discrepancy Task

## Purpose

The `discrepancies`, `resolve` and `correct` verbs: list the discrepancies of the last build with their claims, values, suggested checks and quoted evidence, as text for a person or JSON for an agent, and record a decision about one (a resolved value, an acceptance or a reopening) as an audit event in the fact ledger, or a correction of what a source states in the correction ledger.

## Scope

**In scope:** reading the built DuckDB database read-only, reading and appending to the workspace's fact ledger, status as of the latest audit event. **Out of scope:** re-running detection (the next `build` applies a decision to current values and may reopen it), the Postgres target.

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

- Initial draft (2026-12-20).
- `resolve` takes its ID before or after the options (2026-12-20).
- `correct` finds a statement by its value as stated, keeps the value as typed, and reopens a decision that rested on the statement, D22 (2026-12-26).
- Statements and recording as functions, for `corrections-task`, D23 (2026-12-26).
- `correct --same` and `--different`, D24 (2026-12-26).
