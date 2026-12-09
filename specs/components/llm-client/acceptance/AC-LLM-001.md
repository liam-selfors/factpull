# AC-LLM-001

Covers: R-LLM-001
Kind: generated-test

```gherkin
Given a stub runner that records its arguments and returns returncode 0, stderr "" and stdout
  '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'
  and environ {"PATH": "/bin", "ANTHROPIC_API_KEY": "k", "FACTPULL_CLAUDE": "/opt/claude"}
When call("Be exact.", "Text here", {"type": "object", "required": ["facts"]}, model="claude-sonnet-5-5", runner=stub, environ=environ, timeout=30) is called
Then it returns {"facts": []}
And the stub received argv ["/opt/claude", "-p", "--model", "claude-sonnet-5-5", "--tools", "", "--safe-mode",
  "--settings", '{"verbose":false}', "--output-format", "json", "--json-schema", '{"required":["facts"],"type":"object"}', "--system-prompt", "Be exact."]
  with input "Text here", capture_output True, text True, timeout 30,
  and env {"PATH": "/bin", "FACTPULL_CLAUDE": "/opt/claude"}
And environ still holds "ANTHROPIC_API_KEY"

Given environ {} and the same stub
When call is called with it
Then the stub's argv starts with "claude"
```
