---
id: comp-build-task
title: Build Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-source-discovery, comp-table-ingest, comp-table-modeler, comp-dmt-writer, comp-dmt-runner, comp-record-loader, comp-conversation-pipeline, comp-party-resolver, comp-history-store]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Build Task

## Purpose

The `factpull build` verb: reads every table, JSON, XML and log source in a workspace, builds the model, writes it as a dmt project, has dmt compile, plan and apply it, loads the rows and their provenance, and has dmt test them. Conversations and documents go through the conversation pipeline.

## Scope

**In scope:** the pipeline order, what it loads, its output and exit codes. **Out of scope:** plain text that is not a conversation or document (a later version).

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
- Log sources load as tables through log-reader and tree-flattener, located by line (2026-12-20).
- Skips the whole build when no source, the config and the factpull version changed since the last successful build; `--force` rebuilds (2026-12-21).
- Table provenance locations use the file's own line (delimited) or worksheet row (Excel) (2026-12-21).
- DuckDB builds deploy and load into <db>.next and swap it in after the tests, so changed source shapes don't break apply; dmt's own message is shown when it gives no diagnostic (2026-12-21).
- PostgreSQL tables are emptied before apply when the plan changes them in a way their rows may not survive (D4, 2026-12-21).
- Workspaces with only tables resolve parties too (2026-12-21).
- A provenance location for the whole JSON document reads `document root` (2026-12-21).
- Log provenance quotes the text the line wrote, from `LogRead.written` (2026-12-21).
- A failed build puts the previous project back, so exports describe the database (2026-12-21).
- A DuckDB build stops and lists objects Factpull did not create; `--replace` drops them (D7, 2026-12-22).
- A workspace of only tables resolves parties without a model call (2026-12-23).
- Reading, profiling and the table entities' rows and provenance moved to table-ingest, unchanged in behavior (2026-12-23).
- A ledger or claim registry that cannot be read stops the build with its message (2026-12-23).
- History (2026-12-23, D8): step 2c refuses a history it cannot read; step 9b records the build in history-store before build.json; build.json keeps whether it did.
- Workspace lock (2026-12-23, D8): a build holds the workspace lock, so it never runs during an erase.
