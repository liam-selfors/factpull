---
id: comp-dmt-writer
title: dmt Writer
status: draft
owners: [factpull]
depends_on: [comp-fp-records]
realizes: [P-BUILD-MODEL]
sealed: false
---

# dmt Writer

## Purpose

Writes a logical model as a dmt project, the model file, `dmt_project.yml` and `profiles.yml`, so that dmt can compile, deploy and test it and the user can keep evolving it with dmt.

## Rationale

Follows `D1`.

## Scope

**In scope:** the three files, their exact content, the DuckDB and PostgreSQL profiles. **Out of scope:** running dmt (dmt-runner); loading rows (record-loader).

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
- Foreign key names over 63 characters are shortened with a hash suffix (2026-12-21).
