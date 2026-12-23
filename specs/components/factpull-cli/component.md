---
id: comp-factpull-cli
title: Factpull CLI
status: draft
owners: [factpull]
depends_on: []
realizes: [P-READ-SOURCES, P-BUILD-MODEL]
sealed: false
---

# Factpull CLI

## Purpose

The `factpull` command: routes each verb to the task component that implements it, prints usage and the version.

## Scope

**In scope:** verb routing, usage, version, load errors. **Out of scope:** what each verb does (task components).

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
- Verbs `discrepancies` and `resolve` (2026-12-20).
- Verbs `report` and `review`; version 0.1.0a2 (2026-12-21).
- Verb `history` (2026-12-21).
- Verb `eval` (2026-12-21).
- export verb (2026-12-21).
- Version 0.1.0a3 (2026-12-21).
- Version 0.1.0a4 (2026-12-22).
- The version comes from pyproject.toml or the installed distribution (D10, 2026-12-23).
- `erase` verb (2026-12-23, D8).
