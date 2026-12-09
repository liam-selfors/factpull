# AC-LLM-004

Covers: R-LLM-001
Kind: generated-test

```gherkin
Given a stub runner returning returncode 0, stderr "" and stdout
  '[{"type": "system"}, {"type": "assistant"}, {"type": "result", "is_error": false, "structured_output": {"color": "Red"}}, {"type": "rate_limit_event"}]'
When call("s", "p", {"type": "object"}, model="m", runner=stub, environ={}) is called
Then it returns {"color": "Red"}

Given a stub runner returning returncode 0 and stdout '[{"type": "system"}]'
When call is made with it
Then it raises LlmError with category "bad_output"
```
