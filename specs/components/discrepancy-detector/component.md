---
id: comp-discrepancy-detector
title: Discrepancy Detector
status: draft
owners: [factpull]
depends_on: [comp-fact-ledger]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Discrepancy Detector

## Purpose

Reads the ledger and finds where the facts disagree: claims seen by some extraction passes and not others, claims with competing values, decisions replaced by later ones, and claims resting on a single weak sighting. It picks each claim's current value, keeps every value's history, gives every discrepancy a stable id, status and a suggested check, and writes the audit events that record how each discrepancy came and went.

## Scope

**In scope:** active observations, claims and their values, the four discrepancy kinds, status from audit events, new audit events, suggested checks. **Out of scope:** cross-source checks against table rows (a later milestone); tables (ledger-modeler); writing the ledger (the caller appends the returned events).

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

- Initial draft (disagreement as data, plan doc 2026-12-09).
- Evidence keys stated; criteria for run history, prior events and kind boundaries.
- Echoed instability suppressed; current value ignores a resolution that was reopened (claim matching, Liam 2026-12-10).
- Dropped claims, contradictions, order-free tie-break (Liam, 2026-12-12).
- One contradiction per pair of entities; none for claims matching already merged (Liam, 2026-12-12).
- cross_source discrepancies from cross-checker findings (Liam, 2026-12-12).
- An entity claim's cross_source is skipped when its attribute claim covers the same row (Liam, 2026-12-13).
