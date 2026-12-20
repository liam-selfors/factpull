# AC-BUILD-011

Covers: R-BUILD-003
Kind: generated-test

```gherkin
Given a workspace whose sources folder holds t.csv ("id\n1\n") and bad.json ("{\"a\": }")
When main(["build", "--workspace", w]) is called
Then it returns 3, stderr starts with "factpull: " and contains "invalid JSON",
  and the fake dmt's log is empty
```
