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

Given target "postgres" and each of these as postgres_url: "not a url",
  "postgresql://app@h/crm?sslmode=require", "postgresql://app@h/crm#x", "postgresql://app@h/a/b",
  and, built in the test, "postgresql://app:" + p + "@h/crm" for p in "hunter#2", "hunter/2", "hunter?2" and "hunter@2"
When profile_document is called
Then each raises WriteError, and no message contains "hunter"

Given target "postgres" and postgres_url "postgresql://app:" + "hunter%232" + "@h/crm", built in the test
When profile_document is called
Then it raises nothing and "hunter" appears nowhere in str(result)
```
