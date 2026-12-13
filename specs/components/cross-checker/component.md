---
id: comp-cross-checker
title: Cross Checker
status: draft
owners: [factpull]
depends_on: [comp-llm-client]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Cross Checker

## Purpose

Checks what people said against what the tables say. It pairs each claim from a conversation with the table rows that are about the same thing (a row whose label the claim names, or a row that belongs to the same person or company) and asks a model whether the row agrees, disagrees or says nothing about it, so that "the case is plastic" in a meeting and "case material: rubber" in a design sheet become a cross-source discrepancy.

## Scope

**In scope:** candidate claim and row pairs, the model check, the findings. **Out of scope:** making discrepancies from findings (discrepancy-detector); finding parties (party-resolver).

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

- Initial draft (cross-source checks, Liam 2026-12-12).
- Party rows also through person-valued columns (Liam, 2026-12-13).
- Prompt: a claim that a recorded value is incorrect disagrees even when it repeats the value.
- Lines carry the claim's quote; the prompt says a claim that a value is wrong disagrees (Liam, 2026-12-13).
