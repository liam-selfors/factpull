# AC-LOG-003

Covers: R-LOG-002
Kind: generated-test

```gherkin
Given a file "events.log" containing
  "{\"log_line\": 9, \"level\": \"info\", \"amount\": 1.50, \"tags\": [\"a\"]}\n{\"level\": \"warn\"}\n"
When read_log(path) is called
Then it returns LogRead(format="json", records=[
  {"log_line": "1", "level": "info", "amount": "1.50", "tags": ["a"]},
  {"log_line": "2", "level": "warn"}], written=[{}, {}])

Given a file "kv.log" containing
  "at=info msg=\"deal \\\"D-101\\\" ok\" path=C:\\\\x n=\nat=warn msg=slow at=error\n"
When read_log(path) is called
Then it returns LogRead(format="logfmt", records=[
  {"log_line": "1", "at": "info", "msg": "deal \"D-101\" ok", "path": "C:\\\\x", "n": ""},
  {"log_line": "2", "at": "error", "msg": "slow"}], written=[{}, {}])
```
