# AC-SCAN-003

Covers: R-SCAN-003
Kind: generated-test

```gherkin
Given a temporary directory with no factpull.toml in it or any parent
When main(["scan", "--workspace", dir]) is called
Then it returns 3 and stderr starts with "factpull: factpull.toml: "

Given a workspace made with main(["init", w])
When main(["scan", "--bogus"]) is called
Then it returns 3 and stderr contains "usage: factpull scan"
```
