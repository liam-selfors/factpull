# AC-SCAN-001

Covers: R-SCAN-001
Kind: generated-test

```gherkin
Given a temporary directory d with no subdirectory "ws"
When main(["init", d/ws]) is called
Then it returns 0, d/ws/factpull.toml exists and fp-config's load_config(d/ws) succeeds,
  d/ws/sources is a directory, and stdout is "Created <d/ws>/factpull.toml"

When main(["init", d/ws]) is called a second time
Then it returns 3 and stderr contains "already exists"
```
