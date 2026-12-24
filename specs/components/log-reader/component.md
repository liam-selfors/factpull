---
id: comp-log-reader
title: Log Reader
status: draft
owners: [factpull]
depends_on: [comp-text-decoder]
realizes: [P-READ-SOURCES]
sealed: false
---

# Log Reader

## Purpose

Reads a log file into one record per log entry, detecting the file's
format from its first lines (JSON lines, web access log, syslog,
timestamped levelled lines, logfmt), joining continuation lines such as
stack traces to the entry they belong to, and falling back to one record
per line, so any log loads as a table without a parser written for it.

## Scope

**In scope:** decoding, format detection, field extraction per format,
continuation lines. **Out of scope:** turning records into tables
(tree-flattener); patterns configured by the user (a later version);
parsing timestamps into one form (the profiler types what it can).

## Definitions

A *record* is a `dict` whose values are `str` or `None` (and, for JSON
lines, any tree as tree-reader defines it).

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
- Access and leveled times in ISO 8601 form, with the text as written in `LogRead.written` for provenance; syslog times stay as written (2026-12-21).
