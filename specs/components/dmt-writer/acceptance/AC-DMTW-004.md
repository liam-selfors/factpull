# AC-DMTW-004

Covers: R-DMTW-004
Kind: generated-test

```gherkin
Given any one-entity LogicalModel and an empty temporary project_dir
When write_project(model, project_dir, "mysql", "/w/f.duckdb", "") is called
Then it raises WriteError whose message contains "mysql" and project_dir has no files

Given a LogicalModel with entity "orders" and a relationship to entity "ghosts" that has no entity type
When model_document(model, "main") is called
Then it raises WriteError whose message contains "ghosts"

Given target "postgres" and postgres_url "not a url"
When profile_document is called
Then it raises WriteError
```
