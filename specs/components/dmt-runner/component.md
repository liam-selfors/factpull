---
id: comp-dmt-runner
title: dmt Runner
status: draft
owners: [factpull]
depends_on: []
realizes: [P-BUILD-MODEL]
sealed: false
---

# dmt Runner

## Purpose

Runs the `dmt` command in an output project (compile, plan, apply, test) and turns what dmt prints into structured results: the exit code, each compile diagnostic, and the test counts, so the build can react to them.

## Rationale

Follows `D1`.

## Scope

**In scope:** starting `dmt` as a subprocess with a timeout and extra environment, parsing its diagnostics and test summary. **Out of scope:** writing the project (dmt-writer); deciding what to do about errors (build-task).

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
