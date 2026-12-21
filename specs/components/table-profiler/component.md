---
id: comp-table-profiler
title: Table Profiler
status: draft
owners: [factpull]
depends_on: []
realizes: [P-READ-SOURCES]
sealed: false
---

# Table Profiler

## Purpose

Profiles tables of text cells: a clean column name, a logical type,
nullability and uniqueness for every column, a primary key for every
table, and the foreign keys implied between tables by contained values.
This is how a folder of spreadsheets becomes entities and relationships
without a model call.

## Rationale

Follows `D2`.

## Scope

**In scope:** name normalization, type inference from text, key choice,
inclusion-dependency detection between tables. **Out of scope:** reading
files (tabular-reader); merging with facts from text (schema-inferer).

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
- Names over 63 characters are shortened with a hash suffix (2026-12-21).
- shorten_name exposed; applied after de-duplication suffixes too (2026-12-21).
- Key and link name rules compare against shorten_name of the full table name plus _id, so shortened names keep their keys and links (2026-12-21).
- Relationship candidates from the column's own source are preferred (2026-12-21).
- No value-only links to tables whose key is a row count (2026-12-21).
