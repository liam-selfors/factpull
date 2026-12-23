---
id: comp-fact-extractor
title: Fact Extractor
status: draft
owners: [factpull]
depends_on: [comp-fp-records, comp-llm-client]
realizes: [P-PULL-FACTS]
sealed: false
---

# Fact Extractor

## Purpose

Turns chunks of text into facts with evidence by asking the model, then keeps only facts whose quoted span really occurs in the chunk, with the exact character range it was found at. For conversations it asks for the facts a business acts on: decisions, action items, commitments, risks and open questions, and the people, organizations, products, dates and amounts they name.

## Scope

**In scope:** the prompt and schema, one model call per chunk, span verification, rejections with reasons, de-duplication. **Out of scope:** chunking; normalizing values (value-normalizer); merging entities (entity-resolver); which model is used (the caller passes it).

## Rationale

The span check is how D3 (every fact carries a quoted span that occurs in its source) is enforced.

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

- Initial draft.
- `is_cached` (2026-12-23): whether chunks' replies are all cached, for keeping old chunk layouts.
