# AC-LLM-006

Covers: R-LLM-001
Kind: generated-test

```gherkin
Given a stub runner that returns returncode 0, stderr "" and stdout
  '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": [{"entity_name": "Jos\\ud83d", "\\udc80k": ["a\\ude00"]}]}}'
  (each escape written in the JSON text as a backslash, "u" and four hex digits), and an empty temporary directory d
When call("s", "p", {"type": "object"}, model="m", cache_dir=d, runner=stub) is called
Then it returns {"facts": [{"entity_name": "Jos\ufffd", "\ufffdk": ["a\ufffd"]}]}
And the cache file for cache_key("m", "s", "p", {"type": "object"}) holds that cleaned reply under "response"

Given a cache file in d for cache_key("m", "s", "q", {"type": "object"}) holding exactly
  '{"model": "m", "response": {"facts": [{"entity_name": "Bo\\ud83d"}]}}'
When call("s", "q", {"type": "object"}, model="m", cache_dir=d, runner=<a runner that fails the test if run>) is called
Then it returns {"facts": [{"entity_name": "Bo\ufffd"}]}
```
