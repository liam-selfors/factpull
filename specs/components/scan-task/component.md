---
id: comp-scan-task
title: Scan Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-source-discovery]
realizes: [P-READ-SOURCES]
sealed: false
---

# Scan Task

## Purpose

The `factpull init` and `factpull scan` verbs: create a workspace, and show every source Factpull would read with its kind and whether it changed since the last build.

## Scope

**In scope:** argument parsing, the two verbs' output and exit codes. **Out of scope:** reading source contents.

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
