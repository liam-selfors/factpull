---
id: comp-fact-ledger
title: Fact Ledger
status: draft
owners: [factpull]
depends_on: []
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Fact Ledger

## Purpose

Keeps every observation of every fact Factpull has ever made in a workspace, append-only, together with the run that made it and the audit events about it, so that disagreements between runs, sources and time can be found and traced instead of being overwritten by the next build.

## Scope

**In scope:** the ledger files, run and observation ids, claim keys, appending and reading. **Out of scope:** detecting discrepancies (discrepancy-detector); tables (ledger-modeler).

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
- `remove` (2026-12-23, D8): whole records dropped for `factpull erase`.
