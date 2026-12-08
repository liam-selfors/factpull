# AC-DMTW-003

Covers: R-DMTW-003
Kind: generated-test

```gherkin
Given a LogicalModel with one entity type "t" (primary_key ["id"], field id integer not nullable),
  a temporary project_dir "out/model" that does not exist yet, except that
  "out/model/models/factpull_old.yml" and "out/model/models/keep.yml" exist
When write_project(model, project_dir, "duckdb", "/w/f.duckdb", "") is called
Then it returns the absolute paths of dmt_project.yml, profiles.yml and models/factpull.yml in that order,
  yaml.safe_load of dmt_project.yml equals {"name": "factpull_model", "version": "1.0.0",
  "config-version": 1, "profile": "factpull", "model-paths": ["models"], "defaults": {"schema": "main"}},
  yaml.safe_load of models/factpull.yml equals model_document(model, "main"),
  the text of models/factpull.yml equals yaml.safe_dump(model_document(model, "main"),
  sort_keys=False, allow_unicode=True, default_flow_style=False),
  factpull_old.yml no longer exists and keep.yml still exists
```
