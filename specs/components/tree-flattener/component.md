---
id: comp-tree-flattener
title: Tree Flattener
status: draft
owners: [factpull]
depends_on: []
realizes: [P-READ-SOURCES]
sealed: false
---

# Tree Flattener

## Purpose

Turns one JSON-shaped tree into a parent table and one child table per
nested list, with key and link columns the table profiler recognizes, and
a JSON pointer for every cell, so JSON and XML files load like tables
with exact provenance.

## Scope

**In scope:** choosing the records, flattening nested objects into
columns, child tables for lists, generated key and link columns, cell
text and pointers. **Out of scope:** parsing files (tree-reader); types,
keys and relationships (table-profiler).

## Definitions

*Tree* is as tree-reader defines it. A *JSON pointer* follows RFC 6901:
`""` is the whole tree, and each step is `/` followed by the key or the
0-based list index, with `~` written `~0` and `/` written `~1`.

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

- Initial draft (2026-12-20).
