# AC-LLM-002

Covers: R-LLM-002
Kind: generated-test

```gherkin
Given stub runners that, in turn: raise subprocess.TimeoutExpired; raise FileNotFoundError;
  return returncode 1, stdout '{"is_error": true, "result": "API Error: 429 too many"}';
  return returncode 0, stdout '{"is_error": true, "result": "Please run /login"}';
  return returncode 2, stdout "", stderr "boom";
  return returncode 0, stdout "not json";
  return returncode 0, stdout '{"is_error": false, "result": "sorry"}'
When call is made with each
Then each raises LlmError with category "timeout", "not_found", "rate_limit", "auth", "failed", "bad_output" and "bad_output"
  respectively, the "not_found" message contains "FACTPULL_CLAUDE", the "auth" message contains "Please run /login",
  and the "failed" message contains "boom"
```
