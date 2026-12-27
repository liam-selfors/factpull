---
id: comp-ledger-pipeline
title: Ledger Pipeline
status: draft
owners: [factpull]
depends_on: [comp-fact-ledger, comp-claim-identity, comp-claim-matcher, comp-discrepancy-detector, comp-ledger-modeler, comp-party-resolver, comp-cross-checker]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Ledger Pipeline

## Purpose

Records what each extraction pass of a build observed into the fact ledger, finds the discrepancies across all passes, sources and earlier builds, writes the audit events that follow from them, and returns the ledger tables and a count of open, accepted and resolved discrepancies for the build to load and report.

## Scope

**In scope:** turning extraction results into runs and observations, the order of ledger reads and writes, the summary counts. **Out of scope:** extraction (conversation-pipeline); the detection rules (discrepancy-detector); the tables (ledger-modeler).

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
- Claims matched across names before detection (2026-12-10).
- Contradictions found and passed to detection (2026-12-12).
- Parties and cross-source checks (2026-12-12).
- Claim quotes passed to the cross-check (2026-12-13).
- Passes `claim-matcher` value judgments to the detector (2026-12-20).
- Gives each observation its durable claim ID and the key of its ID's first claim before matching, D9 (2026-12-23).
- Passes the said times of messages to the detector, D15 (2026-12-24).
- Reports each fact's claim and each attribute claim's current value and resolution (D15, 2026-12-24).
- `link` applies `same` and `different` decisions after matching, D24 (2026-12-26).
