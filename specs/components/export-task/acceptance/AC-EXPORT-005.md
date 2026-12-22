# AC-EXPORT-005

Covers: R-EXPORT-004
Kind: generated-test

```gherkin
Given a workspace w with a project directory, the fake dmt, FAKE_DBT_FILES
  "sources/main.yml,models/main/stg_a.sql", and a directory d holding sources/main.yml ("# my sources\n")
When main(["export", "dbt", "--out", d, "--workspace", w]) is called
Then it returns 3, stdout is empty, stderr is
  "factpull: not replacing files in <d> that Factpull did not write or that changed since: sources/main.yml\n",
  d/sources/main.yml still holds "# my sources\n", and d has no models directory and no .factpull-dbt.json

Given a workspace w2 whose <w2>/exports/dbt holds sources/main.yml ("old\n") and models/main/stg_gone.sql
  ("old\n") and no manifest, and FAKE_DBT_FILES "sources/main.yml"
When main(["export", "dbt", "--workspace", w2]) is called
Then it returns 0, stdout is
  "Wrote <w2>/exports/dbt\nRemoved 1 file(s) no longer exported: models/main/stg_gone.sql\n",
  and <w2>/exports/dbt/sources/main.yml holds "generated sources/main.yml\n"

Given a workspace w3 with a project directory, the fake dmt, FAKE_DBT_FILES "sources/main.yml",
  a directory d3 beside a file outside.txt ("x\n"), and d3/.factpull-dbt.json listing
  "../outside.txt" and "/abs.txt" with the SHA-256 of "x\n"
When main(["export", "dbt", "--out", d3, "--workspace", w3]) is called
Then it returns 0, stdout is "Wrote <d3>\n", outside.txt still holds "x\n",
  and the manifest lists only sources/main.yml
```
