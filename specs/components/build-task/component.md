---
id: comp-build-task
title: Build Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-source-discovery, comp-tabular-reader, comp-tree-reader, comp-tree-flattener, comp-table-profiler, comp-table-modeler, comp-dmt-writer, comp-dmt-runner, comp-record-loader, comp-conversation-pipeline]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Build Task

## Purpose

The `factpull build` verb: reads every table, JSON and XML source in a workspace, builds the model, writes it as a dmt project, has dmt compile, plan and apply it, loads the rows and their provenance, and has dmt test them. Conversations and documents go through the conversation pipeline; log sources are reported as skipped.

## Scope

**In scope:** the pipeline order, the rows and provenance it loads, its output and exit codes. **Out of scope:** log sources and plain text that is not a conversation or document (later versions).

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
- Extraction passes, the fact ledger and the Discrepancies line (milestone 4).
- apply runs with --allow-destructive (D4, 2026-12-12).
- Passes the tables to the conversation pipeline for parties and cross-source checks (2026-12-12).
- JSON, JSON Lines and XML sources load as tables through tree-reader and tree-flattener, with JSON-pointer provenance (2026-12-20).
