# AC-EVAL-003

Covers: R-EVAL-004
Kind: generated-test

```gherkin
Given a DuckDB file db in which the test created, in schema main:
  claim (claim_key, entity_type, entity_name, subject, target_name, current_value VARCHAR) with rows
    ("k1", "decision", "Case", "material", NULL, "plastic"), ("k2", "decision", "Case thickness", "value", NULL, "2.5 cm"),
    ("k3", "decision", "Battery", "power", NULL, "battery only"),
    ("k4", "decision", "Regular chip", "supersedes", "Advanced chip", "true") and ("k5", "risk", "Yellow", NULL, NULL, "true");
  discrepancy (discrepancy_id, kind, claim_key, observed_values, source_ids VARCHAR) with rows
    ("d1", "cross_source", "k1", "ami-design-spec row 1: material = Rubber / decision \"Case\": material = plastic",
     "sources/a.vtt, sources/spec.csv"),
    ("d2", "value_conflict", "k2", "2 cm / 2.5 cm", "sources/a.vtt, sources/r.docx"),
    ("d3", "value_conflict", "k3", "battery / battery only", "sources/a.vtt"),
    ("d4", "superseded", "k4", "true", "sources/a.vtt"),
    ("d5", "unstable", "k5", "true", "sources/a.vtt") and
    ("d6", "contradiction", "k1", "x / y", "sources/a.vtt")
And a key k = {"expected": [
    {"id": "x1", "cases": ["c"], "kinds": ["cross_source"], "all": [["rubber"]], "sources": ["sources/spec.csv"]},
    {"id": "x2", "cases": ["c"], "kinds": ["value_conflict", "contradiction"], "all": [["thick"]]},
    {"id": "x3", "cases": ["c"], "kinds": ["superseded"], "all": [["chip"]]},
    {"id": "x4", "cases": ["c"], "kinds": ["superseded"], "all": [["lcd"]]},
    {"id": "x5", "cases": ["other"], "kinds": ["cross_source"], "all": [[""]]}],
  "false_alarms": [{"id": "f1", "kinds": ["value_conflict"], "all": [["battery only"]]},
                   {"id": "f2", "cases": ["other"], "kinds": [], "all": [], "ids": ["d6"]}]}
When score_disagreements(db, k, "c") is called
Then it returns a dict with keys expected, found, recall, missing, totals, by_kind, flags and other, in that order, where
  expected is 4, found 3, recall 0.75 and missing ["x4"];
  totals is {"flags": 5, "real": 3, "noise": 1, "unlabelled": 1, "precision": 0.75, "precision_floor": 0.6};
  by_kind is {"value_conflict": {"flags": 2, "real": 1, "noise": 1, "unlabelled": 0, "precision": 0.5, "precision_floor": 0.5},
    "superseded": {"flags": 1, "real": 1, "noise": 0, "unlabelled": 0, "precision": 1.0, "precision_floor": 1.0},
    "contradiction": {"flags": 1, "real": 0, "noise": 0, "unlabelled": 1, "precision": None, "precision_floor": 0.0},
    "cross_source": {"flags": 1, "real": 1, "noise": 0, "unlabelled": 0, "precision": 1.0, "precision_floor": 1.0},
    "dropped": {"flags": 0, "real": 0, "noise": 0, "unlabelled": 0, "precision": None, "precision_floor": None}},
    with its keys in that order;
  the discrepancy_ids of flags, in order, are ["d2", "d3", "d4", "d6", "d1"], with labels "real", "noise", "real",
    "unlabelled" and "real";
  flags[0] is {"discrepancy_id": "d2", "kind": "value_conflict", "label": "real", "matches": ["x2"],
    "text": "decision | case thickness | value | 2.5 cm | 2 cm / 2.5 cm", "sources": ["sources/a.vtt", "sources/r.docx"]};
  and other is {"unstable": 1}

When score_disagreements(db, None, "c") is called
Then its expected is 0, recall None, missing [], and every flag's label is "unlabelled" with matches []

When score_disagreements(db, k, "other") is called
Then its expected is 1, found 1, and the flag d6 has label "noise"
```
