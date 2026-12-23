---
id: comp-ledger-modeler
title: Ledger Modeler
status: draft
owners: [factpull]
depends_on: [comp-fp-records, comp-record-loader]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Ledger Modeler

## Purpose

Turns the fact ledger and what the discrepancy detector found into tables: every extraction run, every observation with its quote, every claim with its current value and value history, every discrepancy with its status and the observations behind it, the audit trail, and one wide table of open discrepancies that an agent can read on its own to plan what to verify and how to rectify it.

## Scope

**In scope:** the ledger tables, their keys and relationships, their rows. **Out of scope:** detecting discrepancies (discrepancy-detector); writing the ledger (fact-ledger); deploying tables (build-task).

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

- Initial draft (disagreement as data, plan doc 2026-12-09).
- Discrepancy kinds dropped and contradiction (2026-12-12).
- Discrepancy kind cross_source (2026-12-12).
- Claim IDs, a value row per wording of a joined claim and the `claim_join` table, D9 (2026-12-23).
