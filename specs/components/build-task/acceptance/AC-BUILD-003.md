# AC-BUILD-003

Covers: R-BUILD-003
Kind: generated-test

```gherkin
Given a workspace whose only source is t.csv ("id\n1\n"), and a fake dmt that prints
  "models/factpull.yml:3: error E104: bad thing" and exits 1 when its argument is "compile"
When main(["build", "--workspace", w]) is called
Then it returns 1, stderr contains "factpull: dmt compile failed (exit 1)" and
  "  models/factpull.yml:3: error E104: bad thing", the dmt log holds only "compile",
  and stdout's first two lines are
  "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds" and a line starting "Model: 1 entities, 0 relationships -> "

Given a workspace with only memo.md in its sources folder
When main(["build", "--workspace", w]) is called
Then it returns 1 and stderr contains "factpull: no table or conversation sources found"

Given a workspace whose only source is t.csv and FACTPULL_DMT set to "/no/such/dmt"
When main(["build", "--workspace", w]) is called
Then it returns 3 and stderr starts with "factpull: "
```
