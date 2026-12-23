---
id: comp-fp-config
title: Factpull Configuration
status: draft
owners: [factpull]
depends_on: []
realizes: [P-READ-SOURCES, P-BUILD-MODEL]
sealed: false
---

# Factpull Configuration

## Purpose

Finds a workspace and reads its `factpull.toml` into one validated
`Config`, with defaults for every absent key, so every other component
reads settings from one place and a bad setting is reported once, by key,
before any work starts.

## Scope

**In scope:** locating the workspace, parsing and validating
`factpull.toml`, defaults, `${VAR}` expansion in connection URLs, the
default file text `factpull init` writes. **Out of scope:** opening
connections, reading secrets other than through environment variables.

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
- `[output] history` (2026-12-23, D8): on by default; `false` keeps no history.
- Workspace lock (2026-12-23, D8): a build and an erase never run at the same time.
