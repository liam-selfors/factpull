---
id: comp-party-resolver
title: Party Resolver
status: draft
owners: [factpull]
depends_on: [comp-fp-records, comp-record-loader, comp-llm-client]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Party Resolver

## Purpose

Finds the people and companies that are the same across sources: an email sender, a Slack user, a speaker or a name in a fact, and a row of a CSV directory. It joins them by email address and by name (handling "Last, First", initials and company suffixes), lets a model join nicknames and variants that rules cannot, and writes one `party` row per real person or company with every place it was seen.

## Scope

**In scope:** which table columns hold people or companies, deterministic linking, model-assisted linking, the `party` and `party_member` tables. **Out of scope:** checking facts against table rows (cross-checker); merging claims (claim-matcher).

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

- Initial draft (entity resolution milestone, 2026-12-12).
- Person-valued columns (originator, owner, ..._by) become members (2026-12-13).
- A document's own participant is not a member (2026-12-15).
- A recording's own participant is not a member either (2026-12-20).
