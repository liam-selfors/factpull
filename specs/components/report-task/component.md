---
id: comp-report-task
title: Report Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-fact-ledger]
realizes: [P-BUILD-MODEL]
sealed: false
---

# Report Task

## Purpose

The `report` and `review` verbs. `report` prints the decisions made in a window of days (a week by default) and every action item still open, each with its quoted evidence and the open discrepancies about it, as text for a person or JSON for an agent. `review` lists the claims that no observation states with enough confidence, weakest first, with their evidence, so a person can check them. `history` shows, for one entity, every value each claim about it has had: when it was said, in which source and quote, and whether it comes from an earlier version of a source.

## Scope

**In scope:** reading the built DuckDB database read-only, reading discrepancy statuses from the workspace's fact ledger, deciding which runs are current from the `extraction_run` table, dating a claim by the messages it was said in. **Out of scope:** writing anything, re-running detection, rejected facts (they are not stored), the Postgres target.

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
- `history` verb: values over time per claim (2026-12-21).
- Lists a claim's other wordings under it, D9 (2026-12-23).
- Report and history include entities that only have attribute or relationship claims; history names the closest names when none matches, D15 (2026-12-24).
