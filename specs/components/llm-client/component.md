---
id: comp-llm-client
title: LLM Client
status: draft
owners: [factpull]
depends_on: []
realizes: [P-PULL-FACTS]
sealed: false
---

# LLM Client

## Purpose

The one place Factpull calls a model: one request with a system prompt, a user prompt and a JSON Schema, answered by a JSON object that matches it. It runs through the person's `claude` command-line login, and caches answers on disk so a rerun over unchanged text costs nothing.

## Scope

**In scope:** the `claude -p` call, its arguments and environment, error categories, the on-disk cache. **Out of scope:** prompts and schemas (callers own them); an API-key provider (later).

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
