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
  sources folder holds only two real files: "customers.csv" with a
  "company" column naming "ACME Corporation" and "accounts.csv" with a
  "company_name" column naming "Acme Corp"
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

### CS-FACT-004
Covers: P-PULL-FACTS
Kind: generated-test

```gherkin
Given a workspace whose config sets [model] provider = "anthropic" and [extract] passes = 1, whose sources folder holds only
  "box.mbox": one mail from "Ada <a@x.org>", Message-ID <m1@x.org>, dated 4 Mar 2024 10:00:00 +0000, saying
  "Project Alpha costs 2000. Mina owns the Lighthouse project."
  And FACTPULL_CLAUDE naming an executable script that prints
  '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", "entity_type":
  "project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", "value_type": "integer", "quote":
  "Project Alpha costs 2000", "confidence": 0.9}], "groups": [], "links": []}}' and exits 0
  And no reader, pipeline, loader or party component is replaced by a fake
  And the real dmt command, found as in CS-FACT-003, with no fake dmt
  And every "factpull" command below is this repository's code, called in process: "factpull build" is gen/build-task's
  main(["build", ...]) and "factpull correct" is gen/discrepancy-task's main(["correct", ...]), each with "--workspace"
  and the workspace (no installed factpull program is run)
When "factpull build" runs, then (each command run with its arguments as a list, so the quotes below only group words)
  "factpull correct --missing Lighthouse owner Mina --type project --source
  sources/box.mbox --message '<m1@x.org>' --quote 'Mina owns the Lighthouse project.' --note seen" runs, then
  "factpull build" runs again
Then each exits 0, the second build's output has the line "Corrections: 1 applied, 0 not applied, 0 disputed",
  the "observation" table has one row with entity_type "project", entity_name "Lighthouse", attribute "owner",
  value "Mina", source_id "sources/box.mbox", message_id "<m1@x.org>", quote "Mina owns the Lighthouse project.",
  entered_by "person:" followed by some name, and the correction's id as correction_id, and its run_id names an
  "extraction_run" row of kind "correction" whose model_name is "correction"; the "claim" table has a row with
  entity_name "Lighthouse" and subject "owner" whose current_value is "mina"; and the "correction" table has one row,
  with verb "missing" and status "applied"
When "factpull correct --withdraw <that row's correction_id> --note undo" runs and then "factpull build" runs
Then both exit 0, no "observation" or "claim" row names "Lighthouse", no "extraction_run" row has kind "correction",
  and the correction row's status is "withdrawn"
```

### CS-FACT-005
Covers: P-PULL-FACTS
Kind: generated-test

```gherkin
Given the workspace, script and real dmt of CS-FACT-004, built once with "factpull build", every "factpull" command
  run in process as CS-FACT-004 states
When "factpull correct Alpha cost 2500 --misread --note 'it says 2500'" runs and then "factpull build" runs
Then both exit 0, the "project" table's row "Alpha" has cost 2500, its "claim" row (entity_name "Alpha", subject
  "cost") has current_value "2500", the observation of that claim has value "2500" and stated_value "2000", and the
  "correction" table has one row, with verb "misread" and status "applied"
When that correction is withdrawn with "factpull correct --withdraw <its id> --note undo", then
  "factpull correct Alpha cost --not-a-fact --note 'an estimate'" runs and then "factpull build" runs
Then each exits 0, no "claim" row with entity_name "Alpha" and subject "cost" has support greater than 0, the
  "project" table has no row "Alpha" or that row's cost is null, and the "correction" table holds a row with verb
  "not_a_fact" and status "applied"
```
