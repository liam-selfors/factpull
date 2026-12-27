---
id: comp-claim-linker
title: Claim Linker
status: draft
owners: [factpull]
depends_on: [comp-correction-ledger, comp-discrepancy-detector]
realizes: [P-PULL-FACTS]
sealed: false
---

# Claim Linker

## Purpose

Applies a person's decisions that two facts are one, or that one fact is
two, to a build's matched observations: it gives the observations of a
joined fact one claim key, and those of separated facts different ones,
says which decisions applied, and keeps contradicting ones from applying.
The ledger is never changed, so withdrawing a decision gives back exactly
what was there before it.

## Scope

**In scope:** `same` and `different` decisions about attribute claims,
their claim keys, statuses, disputes and closing notes, and what follows
for contradictions and value judgments. **Out of scope:** recording the
decisions (`discrepancy-task`), their file (`correction-ledger`), matching
by names or by model (`claim-identity`, `claim-matcher`), entity and
relationship claims.

## Definitions

- **Decision** — a correction record whose `verb` is `same` or
  `different` and whose target is a link: two claim IDs.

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

- Initial draft, D24 (2026-12-26).
