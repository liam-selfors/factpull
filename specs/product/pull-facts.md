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
Given a workspace whose config sets the model provider to "none" and whose
  sources folder holds three real files: "customers.csv" with a "company"
  column naming "ACME Corporation", "accounts.csv" with a "company_name"
  column naming "Acme Corp", and "note.vtt", a WebVTT transcript with one
  cue that mentions neither company
  And no reader, pipeline or party component is replaced by a fake
  And the real dmt command: the file "dmt" in the folder of the running
  Python interpreter (os.path.dirname(sys.executable), links not
  resolved), named by FACTPULL_DMT; when it is missing the test fails, it
  is not skipped, and no fake dmt is written
When "factpull build" runs
Then it exits 0 and the "party" table holds exactly one "organization" row
  for the two names, with 2 members
  And the "party_member" table links that row's "party_id" to one table row
  of "sources/customers.csv" and one of "sources/accounts.csv"
```
