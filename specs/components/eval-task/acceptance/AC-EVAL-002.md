# AC-EVAL-002

Covers: R-EVAL-003
Kind: generated-test

```gherkin
Given a DuckDB file db in which the test created, in schema main:
  entity (entity_key BIGINT, entity_type, name, participant_id VARCHAR) with rows (1, "decision", "Plastic case", NULL),
    (2, "decision", "Advanced chip", NULL), (3, "decision", "Regular chip", NULL), (4, "person", "Bob", NULL) and
    (5, "decision", "Rating of 5", NULL);
  fact (entity_type, entity_name, kind, attribute, value, source_id VARCHAR) with rows
    ("decision", "plastic case", "entity", NULL, NULL, "sources/a.vtt"),
    ("decision", "Plastic case", "attribute", "material", "plastic", "sources/a.vtt"),
    ("decision", "Regular chip", "entity", NULL, NULL, "sources/a.vtt"),
    ("decision", "Regular chip", "relationship", NULL, NULL, "sources/a.vtt"),
    ("decision", "Advanced chip", "entity", NULL, NULL, "sources/a.vtt"),
    ("person", "Bob", "entity", NULL, NULL, "sources/b.mbox") and
    ("decision", "Rating of 5", "entity", NULL, NULL, "sources/a.vtt");
  entity_link (from_entity_key BIGINT, relation VARCHAR, to_entity_key BIGINT) with the row (3, "supersedes", 2)
And a key k = {"expected": [
    {"id": "e1", "source": "sources/a.vtt", "types": ["decision"], "all": [["plastic"], ["material"]]},
    {"id": "e2", "source": "sources/a.vtt", "types": ["decision"], "all": [["regular"]],
     "link": {"relation": "supersedes", "all": [["ADVANCED"]]}},
    {"id": "e3", "source": "sources/a.vtt", "types": ["decision"], "all": [["rubber"]]},
    {"id": "e4", "source": "sources/c.pdf", "types": ["*"], "all": [["x"]]},
    {"id": "e5", "types": ["person"], "all": [["bob"]]}],
  "noise": [{"id": "n1", "types": ["decision"], "any": ["rating"]},
            {"id": "n2", "types": ["person"], "any": [""], "single_word": true},
            {"id": "n3", "types": ["decision"], "any": ["cas"]}],
  "complete": [{"source": "sources/a.vtt", "types": ["decision"]}, {"source": "sources/c.pdf", "types": ["*"]}]}
When score_extraction(db, [k], ["sources/a.vtt", "sources/b.mbox"]) is called
Then it returns exactly
  {"expected": 4, "found": 3, "recall": 0.75, "missing": ["e3"], "found_ids": ["e1", "e2", "e5"], "noise": 2, "noise_by_item": {"n1": 1, "n2": 1, "n3": 0},
   "facts": 7, "entities": 5, "precision_entities": 4, "precision_matched": 2, "precision": 0.5}
  with its keys in that order

When score_extraction(db, [{"expected": [], "noise": []}], ["sources/a.vtt"]) is called
Then its "expected" is 0, "recall" None, "missing" [], "found_ids" [], "noise" 0 and "precision" None

Given a DuckDB file empty holding only main.t (x INTEGER)
When score_extraction(empty, [k], ["sources/a.vtt"]) is called
Then its "found" is 0, "facts" 0, "entities" 0 and "precision" None
```
