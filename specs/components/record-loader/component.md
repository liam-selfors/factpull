---
id: comp-record-loader
title: Record Loader
status: draft
owners: [factpull]
depends_on: [comp-fp-records]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Record Loader

## Purpose

Loads rows into the tables dmt deployed, converting each text cell to its field's logical type, and loads the provenance table that ties every loaded value to where it came from.

## Rationale

Follows `D3`. `carry_audit` exists because a DuckDB build loads into a
new file and swaps it in (D7). Every table Factpull builds is a
projection of the sources and is rebuilt (D4), and objects a person adds
are not kept (D7). `main.dmt_audit` is neither: it is dmt's record of
each apply, with the manifest applied, so it is the database's own
history and carries over. It is copied after the build's own apply, not
before, because `dmt plan` reads the previous manifest from it, and a
new file must be planned from scratch. `main.dmt_deploy_lock` holds only
a transient lock and is not carried.

## Scope

**In scope:** converting text to typed values, inserting rows into DuckDB or PostgreSQL, replacing earlier loads, the provenance table. **Out of scope:** creating the modelled tables (dmt apply); choosing the rows (build-task).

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
- DuckDB loads in bulk through COPY from a temporary CSV file; `ProvenanceRow` uses slots (2026-12-21).
- Provenance may be a one-pass iterable; rows and provenance are streamed to the COPY file (2026-12-21).
- NULL written as unquoted \N so one-column tables also use COPY; iteration errors become LoadError (2026-12-21).
- PostgreSQL loads empty all tables in one TRUNCATE and check foreign keys at the end, so tables that refer to each other can be loaded and reloaded; a foreign key from a table of the user stops the load (2026-12-21).
- `empty_tables` empties Factpull's PostgreSQL tables before a model change their rows may not survive (D4, 2026-12-21).
