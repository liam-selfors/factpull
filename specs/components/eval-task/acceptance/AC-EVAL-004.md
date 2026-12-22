# AC-EVAL-004

Covers: R-EVAL-002 R-EVAL-005
Kind: generated-test

```gherkin
Given a temporary directory t, the current directory being t, holding a.vtt ("A"), spec.csv ("S"), cache/x.json ("{}"),
  ek.json {"expected": [{"id": "e1", "source": "sources/a.vtt", "types": ["decision"], "all": [["plastic"]]}], "noise": []},
  dk.json {"expected": [{"id": "x1", "cases": ["c"], "kinds": ["cross_source"], "all": [["rubber"]]}],
           "false_alarms": [{"id": "f1", "kinds": ["value_conflict"], "all": [["battery only"]]}]} and
  cases.json {"cases": [{"id": "c", "sources": ["a.vtt", "spec.csv"], "extraction_keys": ["ek.json"],
              "disagreement_key": "dk.json"}], "not_scored": [{"path": "logs/x.log", "why": "No key."}]}
And a build callable that records each workspace, its factpull.toml text and its files, and creates, at fp-config
  load_config(workspace).output.duckdb_path, a DuckDB file with main tables (all VARCHAR except entity_key BIGINT)
  entity (entity_key, entity_type, name, participant_id), fact (entity_type, entity_name, kind, attribute, value, source_id),
  entity_link (from_entity_key, relation, to_entity_key), claim (claim_key, entity_type, entity_name, subject, target_name,
  current_value) and discrepancy (discrepancy_id, kind, claim_key, observed_values, source_ids), where on its k-th call:
  entity holds (1, "decision", "Plastic case", NULL) and fact ("decision", "Plastic case", "entity", NULL, NULL, "sources/a.vtt")
  for k 1 and 2 only; claim holds ("k1", "decision", "Case", "material", NULL, "plastic") and ("k7", "decision", "Case",
  "colour", NULL, "red"); discrepancy holds ("d1", "cross_source", "k1", "rubber / plastic", "sources/a.vtt, sources/spec.csv")
  always, ("d3", "value_conflict", "k1", "battery / battery only", "sources/a.vtt") for k 1, and ("d7", "contradiction",
  "k7", "red / blue", "sources/a.vtt") for k 3; and returns 0
When main(["eval", "--cases", "cases.json", "--out", "out", "--cache", "cache"], build=build,
  now=lambda: "2026-12-21T16:00:00Z") is called
Then it returns 0, stdout is "c run 1/3: building\nc run 1/3: ok\n" followed by the same two lines for runs 2 and 3, then
  "Wrote out/results.json and out/results.md\n"
And build was called with <t>/out/work/c/run-1, run-2 and run-3 (absolute), each holding at the call factpull.toml equal to
  fp-config default_config_text(), sources/a.vtt "A", sources/spec.csv "S" and .factpull/llm/x.json "{}"
And json.loads(out/results.json) has keys factpull, started_at, finished_at, runs_per_case, cases and not_scored in that
  order, runs_per_case 3, not_scored [{"path": "logs/x.log", "why": "No key."}], and cases[0] has id "c", sources
  ["sources/a.vtt", "sources/spec.csv"], three runs each with ok True, and a summary where:
  extraction.recall is {"mean": 0.6667, "min": 0.0, "max": 1.0, "stdev": 0.4714}, extraction.found_in_runs is {"e1": 2},
  disagreements.precision is {"mean": 0.8333, "min": 0.5, "max": 1.0, "stdev": 0.2357},
  stability is {"flags_seen": 3, "in_every_run": 1, "changed": 2, "changed_share": 0.6667},
  baselines.every_flag is {"flags": 3, "real": 1, "noise": 1, "unlabelled": 1, "precision": 0.5, "precision_floor": 0.3333,
    "recall": 1.0},
  baselines.majority is {"flags": 1, "real": 1, "noise": 0, "unlabelled": 0, "precision": 1.0, "precision_floor": 1.0,
    "recall": 1.0},
  and unlabelled is [{"discrepancy_id": "d7", "kind": "contradiction", "text": "decision | case | colour | red | red / blue",
    "runs": 1}]

Given a new build callable that behaves the same, its calls counted from 1 again
When main(["eval", "--cases", "cases.json", "--out", "two", "--runs", "2"], build=<that callable>,
  now=lambda: "2026-12-21T16:00:00Z") is called
Then it returns 0 and cases[0]["summary"]["extraction"]["found_in_runs"] of two/results.json is {"e1": 2}

When summarize(<cases[0]["runs"] of out/results.json>, <dk.json loaded>, "c", digits=None) is called
Then its extraction.recall mean is statistics.mean([1.0, 1.0, 0.0]) (2 / 3, not 0.6667), its stability
  changed_share is 2 / 3, and its baselines.every_flag precision_floor is 1 / 3
```
