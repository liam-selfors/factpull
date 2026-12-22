---
id: comp-export-task
title: Export Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-dmt-runner]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Export Task

## Purpose

The `export` verb: hands the built model to the tools people already use,
by having dmt export an entity-relationship diagram (Mermaid, DBML,
PlantUML, Graphviz or SVG) or dbt source and contract YAML from the dmt
project that `factpull build` wrote.

## Scope

**In scope:** arguments, default output paths, the dmt commands run, the
output and exit codes. **Out of scope:** the diagram and dbt formats
themselves (dmt).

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

- Initial draft (2026-12-21).
- dbt export changes only its own files, known from a manifest, and removes those it no longer writes (2026-12-21).
- Without a manifest, the default dbt folder is upgraded without deleting anything (2026-12-21).
