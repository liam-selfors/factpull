---
id: comp-dmt-writer
title: dmt Writer
status: draft
owners: [factpull]
depends_on: [comp-fp-records]
realizes: [P-BUILD-MODEL]
sealed: false
---

# dmt Writer

## Purpose

Writes a logical model as a dmt project, the model file, `dmt_project.yml` and `profiles.yml`, so that dmt can compile, deploy and test it and the user can keep evolving it with dmt.

## Rationale

Follows `D1`.

The password is escaped inside the template because dmt parses
`profiles.yml` after rendering it. Without that, a password holding a
quote, a backslash or a line break would break the file or change value.
Jinja's `tojson` is not enough: it writes characters outside the basic
plane as surrogate pairs, which YAML does not join.

Text is made literal over the whole file, not field by field, so a field
added later is covered too.

## Scope

**In scope:** the three files, their exact content, the DuckDB and PostgreSQL profiles. **Out of scope:** running dmt (dmt-runner); loading rows (record-loader).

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
- Foreign key names over 63 characters are shortened with a hash suffix (2026-12-21).
- `profiles.yml` for PostgreSQL survives being rendered before it is parsed, with any password (2026-12-21).
- A PostgreSQL URL with an option or an unencoded reserved character is refused (2026-12-21).
- No text from a source, a model answer or the config is rendered as a template by dmt (2026-12-21).
