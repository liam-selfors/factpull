---
id: comp-correction-ledger
title: Correction Ledger
status: draft
owners: [factpull]
depends_on: [comp-fact-ledger, comp-discrepancy-detector, comp-fp-records, comp-record-loader]
realizes: [P-PULL-FACTS]
sealed: false
---

# Correction Ledger

## Purpose

Keeps a person's corrections of what sources state: that a source
was wrong, that Factpull misread it, that a statement is not a fact,
that a fact was missed, or that two facts are one or one fact is two. Stores them append-only beside the fact ledger,
applies them to a build's observations and table cells, and says for each
whether it still applies.

## Scope

**In scope:** the corrections file, correction ids, which corrections are
in force, applying them to observations, matching them to table cells,
their status, and the `correction` table. **Out of scope:** the command
(`discrepancy-task`), reading tables (`table-ingest`), detection
(`discrepancy-detector`).

## Definitions

None.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

`<ledger_dir>/corrections.jsonl`.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Initial draft (2026-12-26).
- A correction still applies when its sentence is quoted differently or its message has another id, and corrections about one statement are disputed however they are spelled, D22 (2026-12-26).
- Keeps `same` and `different` decisions about facts, D24 (2026-12-26).
