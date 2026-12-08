---
id: P-PULL-FACTS
title: Factpull Pulls Facts With Evidence
status: draft
owners: [factpull]
---

# Factpull Pulls Facts With Evidence

## Purpose

Factpull finds the real data points in every source (entities, attribute
values, dates, amounts and relationships) and turns them into clean,
consistent records. Every fact carries evidence: the source, the location
and the exact text it was read from, so a person can check any value.

## Scope

In scope: deterministic reading of tables and trees; model-based
extraction from text with quoted spans; rejecting facts whose quoted span
is not in the source; normalizing dates, amounts, units and booleans;
merging records that name the same entity. Out of scope: facts that need
reasoning across more than one chunk of text.

## Capability scenarios

### CS-FACT-001
Covers: P-PULL-FACTS
Kind: generated-test

```gherkin
Given a text source "Acme Corp hired Jane Doe as CFO on 3 March 2025."
  and a model stub that returns a fact for that sentence
When "factpull extract" runs
Then the facts file holds a fact whose evidence names the source, a
  character range inside it and the quoted span "Acme Corp"
```

### CS-FACT-002
Covers: P-PULL-FACTS
Kind: generated-test

```gherkin
Given a model stub that returns a fact whose quoted span does not occur
  in its chunk
When "factpull extract" runs
Then that fact is not in the facts file and the run's report lists it
  as rejected with reason "span_not_found"
```

### CS-FACT-003
Covers: P-PULL-FACTS
Kind: generated-test

```gherkin
Given one source naming "ACME Corporation" and another naming "Acme Corp"
  as the same company
When "factpull build" runs
Then the company table holds one row for them, and the provenance table
  links that row to both sources
```
