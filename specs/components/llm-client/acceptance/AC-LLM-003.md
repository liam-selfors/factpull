# AC-LLM-003

Covers: R-LLM-003
Kind: generated-test

```gherkin
Given a stub runner that records its arguments and returns returncode 0, stderr "" and stdout
  '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'
  and an empty temporary directory d
When call("s", "p", {"type": "object"}, model="m", cache_dir=d, runner=stub) is called twice
Then both return {"facts": []}, the stub ran once, and the file d/<k[:2]>/<k>.json exists where k is cache_key("m", "s", "p", {"type": "object"}),
  holding exactly '{"model": "m", "response": {"facts": []}}'
And cache_key("m", "s", "p", {"type": "object"}) is 64 lowercase hex characters and differs from cache_key("m2", "s", "p", {"type": "object"})

Given a stub runner that returns returncode 1 and stdout '{"is_error": true, "result": "x"}'
When call is made with cache_dir d2
Then it raises LlmError and d2 holds no file
```
