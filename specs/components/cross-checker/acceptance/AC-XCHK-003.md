# AC-XCHK-003

Covers: R-XCHK-003
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, a claim (types.SimpleNamespace) {claim_key "k1",
  kind "entity", entity_type "decision", entity_name "case material", subject None, current_value "true"}, a table
  {"source_id": "s", "entity": "t", "columns": ["item"], "rows": [["case material"]]}, and FACTPULL_CLAUDE naming an executable
  script that prints '{"type": "result", "is_error": false, "structured_output": {"checks": [{"n": 1, "verdict": "disagrees",
  "column": "item", "confidence": 0.9}]}}' and exits 0
When find_cross_source([claim], [table], [], model="m", repo_root=r) is called
Then it returns one finding with claim_key "k1", row 1 and column "item", because llm-client was loaded from the tool root
  (the parent of the gen directory holding cross_checker.py) and its call ran the script
```
