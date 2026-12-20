---
id: comp-source-discovery
title: Source Discovery
status: draft
owners: [factpull]
depends_on: [comp-fp-records]
realizes: [P-READ-SOURCES]
sealed: false
---

# Source Discovery

## Purpose

Turns the source paths a user configured into a sorted list of file
sources, each with its source id, kind, media type and content hash, and
compares that list with the previous run's so later stages read only new
and changed sources.

## Scope

**In scope:** walking files and folders, excluding hidden and excluded
files, detecting kind and media type from the file extension, hashing,
the run state file. **Out of scope:** reading file contents beyond
hashing; database tables (database-reader).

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
- Audio files are sources of kind `audio` (2026-12-20).
