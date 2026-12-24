---
id: comp-tree-reader
title: Tree Reader
status: draft
owners: [factpull]
depends_on: [comp-text-decoder]
realizes: [P-READ-SOURCES]
sealed: false
---

# Tree Reader

## Purpose

Reads JSON, JSON Lines and XML files into one JSON-shaped tree each, with
numbers kept as their literal text, so the flattener treats every
semi-structured file the same way.

## Scope

**In scope:** decoding, parsing JSON and JSON Lines, turning XML elements,
attributes and text into objects, lists and strings, refusing XML entity
declarations. **Out of scope:** turning trees into tables
(tree-flattener); Slack export zips (chat-reader).

## Definitions

A *tree* is a value made only of `dict` (string keys, insertion order
kept), `list`, `str`, `bool` and `None`.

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

- Initial draft (2026-12-20).
