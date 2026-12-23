---
id: comp-claim-identity
title: Claim Identity
status: draft
owners: [factpull]
depends_on: [comp-fact-ledger]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Claim Identity

## Purpose

Gives each claim of the ledger a durable `claim_id`: a later pass or run that names the same claim differently keeps its ID, by rules that compare names, slots, values and evidence spans, without a model call. The IDs are kept in an append-only registry beside the ledger, so they never change.

## Scope

**In scope:** matching new observations to existing IDs, the registry file, recovering a registry cut off by a killed build. **Out of scope:** canonical keys from shared evidence and model grouping (claim-matcher), discrepancies, tables.

## Definitions

No deltas from `specs/glossary.md`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

`<ledger_dir>/claims.jsonl`, see the interface.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Durable claim IDs, D9 (2026-12-23).
- `remove` (2026-12-23, D8): whole records dropped for `factpull erase`.
