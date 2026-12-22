---
id: comp-eval-task
title: Eval Task
status: draft
owners: [factpull]
depends_on: [comp-fp-config, comp-build-task]
realizes: [P-PULL-FACTS, P-BUILD-MODEL]
sealed: false
---

# Eval Task

## Purpose

The `eval` verb: a repeatable measurement of how well Factpull pulls facts and finds disagreements. It builds each case of a cases file (a set of sample sources) in a fresh workspace several times, scores every run against answer keys with fixed matching rules, and writes a machine-readable results file and a short Markdown summary: fact recall, noise and precision, disagreement recall and precision per kind, how stable the flags are between runs on unchanged files, and a majority-vote baseline.

## Scope

**In scope:** reading the cases file and answer keys, preparing workspaces, running `build-task`, reading each built DuckDB database read-only, scoring, aggregating runs, writing `results.json` and `results.md`. **Out of scope:** writing answer keys (they are written from the source text beforehand), judging facts or flags with a model, the Postgres target.

## Definitions

- **Case** — a named set of sample files built together in one workspace, with the answer keys that score it.
- **Run** — one fresh build of a case.
- **Flag** — a discrepancy of a run whose kind is scored: `value_conflict`, `superseded`, `contradiction`, `cross_source` or `dropped`.
- **Label** — for a flag, `real` (it matches an expected disagreement), `noise` (it matches a known false alarm and no expected disagreement) or `unlabelled`.

## Behavior

See `requirements/`.

## Interfaces

See `interface/`.

## Data

The cases file and the two answer key formats are described in `interface/library.md`.

## Acceptance criteria

See `acceptance/`.

## Non-functional constraints

See `constraints.md`.

## Open questions

None.

## Change log

- Initial draft (2026-12-21).
- Record the found items of every run, so `found_in_runs` counts items found in all runs (2026-12-21).
- results.md rounds each percentage once, from unrounded summaries (2026-12-21).
