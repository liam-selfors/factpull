# AC-EXPORT-004

Covers: R-EXPORT-004
Kind: generated-test

```gherkin
Given a workspace w with a project directory, the fake dmt, FAKE_DBT_FILES
  "sources/main.yml,models/main/stg_a.sql,models/main/stg_b.sql", and a directory d
  holding only notes.md ("mine\n")
When main(["export", "dbt", "--out", d, "--workspace", w]) is called
Then it returns 0, stdout is "Wrote <d>\n", d holds notes.md and the three files, and
  d/.factpull-dbt.json, read as JSON, is {"files": {each of the three paths: the SHA-256
  of "generated <path>\n"}}

Given FAKE_DBT_FILES then set to "sources/main.yml,models/other/stg_a.sql"
When the same call is made again
Then it returns 0, stdout is
  "Wrote <d>\nRemoved 2 file(s) no longer exported: models/main/stg_a.sql, models/main/stg_b.sql\n",
  d/models/main no longer exists, d/models/other/stg_a.sql and notes.md exist,
  and the manifest lists exactly sources/main.yml and models/other/stg_a.sql

Given d/models/other/stg_a.sql then rewritten as "edited\n" and FAKE_DBT_FILES set to "sources/main.yml"
When the same call is made again
Then it returns 0, stdout is "Wrote <d>\nKept models/other/stg_a.sql: changed since Factpull wrote it\n",
  d/models/other/stg_a.sql still holds "edited\n", and the manifest lists only sources/main.yml
```
