---
id: comp-fp-records
title: Factpull Records
status: draft
owners: [factpull]
depends_on: []
realizes: [P-READ-SOURCES, P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Factpull Records

## Purpose

Defines the data every Factpull stage passes to the next (sources,
locations, chunks, facts with evidence, and the logical model) and turns
each to and from plain JSON, so stages can be run, cached and inspected
one at a time.

## Scope

**In scope:** the data classes in `interface/data/`, JSON round trips,
JSON Lines files of facts, a stable fact id. **Out of scope:** reading
sources, validating a model against dmt's format (dmt-writer and dmt do).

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
- Facts file format and validation order in the interface; defaults as R-REC-005; criteria AC-REC-006..010 (first generation scored 0.605 on mutation).
- Source kind `audio` for meeting recordings (2026-12-20).
