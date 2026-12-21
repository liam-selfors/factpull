# AC-EXPORT-003

Covers: R-EXPORT-003
Kind: generated-test

```gherkin
Given a workspace w with factpull.toml defaults and no <w>/model directory
When main(["export", "erd", "--workspace", w]) is called
Then it returns 3 and stderr is "factpull: no model at <w>/model; run factpull build first\n"

Given a workspace w with a project directory and a fake dmt that prints
  "models/factpull.yml:3: error E104: bad thing" and exits 1
When main(["export", "erd", "--workspace", w]) is called
Then it returns 1 and stderr is "factpull: dmt erd export failed (exit 1)\n  models/factpull.yml:3: error E104: bad thing\n"

Given a workspace w with a project directory and a fake dmt that prints "boom" to stderr and exits 3
When main(["export", "dbt", "--workspace", w]) is called
Then it returns 1 and stderr is "factpull: dmt dbt export failed (exit 3)\n  boom\n"

Given a workspace w with a project directory and FACTPULL_DMT set to "/no/such/dmt"
When main(["export", "erd", "--workspace", w]) is called
Then it returns 3 and stderr starts with "factpull: "
```
