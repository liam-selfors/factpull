---
id: comp-table-modeler
title: Table Modeler
status: draft
owners: [factpull]
depends_on: [comp-fp-records, comp-table-profiler]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Table Modeler

## Purpose

Turns table profiles and the inclusions between them into a logical model, with one entity type per table, a primary key for every entity and one relationship per inclusion, with no model call, so a folder of spreadsheets becomes a model on its own.

## Rationale

Follows `D2`.

## Scope

**In scope:** entity types, fields, keys and relationships from profiles. **Out of scope:** merging with facts pulled from text (schema-inferer); writing dmt files (dmt-writer).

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
- Surrogate key names pass through shorten_name (2026-12-21).
- Table descriptions name the source's file, not its path (2026-12-21).
