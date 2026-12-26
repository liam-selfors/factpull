---
id: comp-claim-matcher
title: Claim Matcher
status: draft
owners: [factpull]
depends_on: [comp-fact-ledger, comp-llm-client, comp-discrepancy-detector]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Claim Matcher

## Purpose

Decides which observations are about the same claim even when they name it differently. Names that two extraction passes gave to the same quoted words become one entity, and a model call groups claims from any source that state the same property of the same thing, so that a later correction ("$4 MM, not $5 MM") meets the claim it corrects and shows up as a value conflict instead of two unrelated facts.

## Scope

**In scope:** entity aliases from shared evidence, model-matched attribute claims, canonical claim keys on observations. **Out of scope:** detecting discrepancies (discrepancy-detector); merging entities in the conversation tables (a later entity-resolution milestone).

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

- Initial draft (match claims across names, 2026-12-10).
- Contradictions across types and sources (2026-12-12).
- `judge_values`: the model judges whether differing values of one claim are the same in other words, not comparable, or a real conflict (2026-12-20).
