# AC-EXPORT-002

Covers: R-EXPORT-002
Kind: generated-test

```gherkin
Given a workspace w with factpull.toml defaults, a project directory <w>/model holding dmt_project.yml, and the fake dmt
When main(["export", "erd", "--workspace", w]) is called
Then it returns 0, stdout is "Wrote <w>/exports/erd.mmd\n", <w>/exports/erd.mmd holds "diagram",
  and the dmt log's line is "erd export --format mermaid --out <w>/exports/erd.mmd"

When main(["export", "erd", "--format", "dbml", "--out", "out/d.dbml", "--workspace", w]) is called
  from a current directory c
Then it returns 0 and the dmt log's last line is "erd export --format dbml --out <c>/out/d.dbml"

When main(["export", "dbt", "--contracts", "--workspace", w]) is called
Then it returns 0, stdout is "Wrote <w>/exports/dbt\n", the dmt log's last line is
  "dbt export --out " followed by a directory that no longer exists and " --contracts",
  and <w>/exports/dbt/sources/main.yml holds "generated sources/main.yml\n"
```
