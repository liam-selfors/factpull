# AC-FX-006

Covers: R-FX-005
Kind: generated-test

```gherkin
Given chunks c1 (text "Ada owns the plan.") and c2 (text "  \n") of source "s", an empty temporary directory d, and a
  stub call that returns {"facts": []}
When is_cached([c1, c2], model="m", cache_dir=d) is called
Then it returns False
When extract([c1, c2], model="m", call=<llm-client's call with its runner stubbed to print a valid result>,
  cache_dir=d) has run once, and is_cached([c1, c2], model="m", cache_dir=d) is called
Then it returns True, and is_cached([c1], model="other", cache_dir=d) returns False
And is_cached([], model="m", cache_dir=d) and is_cached([c2], model="m", cache_dir=d) return True
```
