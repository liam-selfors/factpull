# AC-LLM-005

Covers: R-LLM-004
Kind: generated-test

```gherkin
Given a stub runner that returns returncode 0, stderr "" and stdout
  '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []},
    "usage": {"input_tokens": 3, "cache_creation_input_tokens": 2577, "cache_read_input_tokens": 1936, "output_tokens": 710,
              "service_tier": "standard"}}',
  an empty temporary directory d, and reset_usage() called
When call("s", "p", {"type": "object"}, model="m", cache_dir=d, runner=stub) is called twice
Then both return {"facts": []} and the stub ran once
And the file d/<k[:2]>/<k>.json, k being cache_key("m", "s", "p", {"type": "object"}), holds exactly
  '{"model": "m", "response": {"facts": []}, "usage": {"cache_read": 1936, "cache_write": 2577, "output": 710, "uncached": 3}}'
And usage_totals() is {"calls": 1, "cached": 1, "unrecorded": 0, "uncached": 3, "cache_write": 2577, "cache_read": 1936, "output": 710}

Given reset_usage() called, and a cache file for cache_key("m", "s", "q", {"type": "object"}) in d holding exactly
  '{"model": "m", "response": {"facts": [1]}}'
When call("s", "q", {"type": "object"}, model="m", cache_dir=d, runner=<a runner that fails the test if run>) is called
Then it returns {"facts": [1]}
And usage_totals() is {"calls": 0, "cached": 1, "unrecorded": 0, "uncached": 0, "cache_write": 0, "cache_read": 0, "output": 0}

Given reset_usage() called, and a stub runner whose stdout is
  '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}' (no usage)
  followed by one whose stdout is '{"type": "result", "is_error": false, "result": "", "usage": {"input_tokens": 5,
  "output_tokens": "x"}}' (usage, but no structured_output)
When call("s", "r", {"type": "object"}, model="m", runner=<the first>) is called
And call("s", "t", {"type": "object"}, model="m", runner=<the second>) is called, raising LlmError with category "bad_output"
Then usage_totals() is {"calls": 2, "cached": 0, "unrecorded": 1, "uncached": 5, "cache_write": 0, "cache_read": 0, "output": 0}
```
