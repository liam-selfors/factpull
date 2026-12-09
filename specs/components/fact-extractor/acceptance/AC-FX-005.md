# AC-FX-005

Covers: R-FX-004
Kind: generated-test

```gherkin
Given fp-records facts, each with evidence source_id "s" and the stated location start and quote:
  d1 entity decision "Include LCD" (start 10, quote "we add an LCD"), a1 entity action_item "x" (start 20),
  d2 entity decision "advanced chip" (start 30, quote "advanced chip"), d3 entity decision "include lcd" (start 40),
  d4 entity decision "Remove LCD" (start 50, quote "the LCD goes")
  and a stub call that records its arguments and returns {"links": [{"newer": 3, "older": 1, "confidence": 0.9},
  {"newer": 1, "older": 3, "confidence": 0.9}, {"newer": 3, "older": 2, "confidence": 0.3},
  {"newer": 3, "older": 9, "confidence": 0.9}, {"newer": 3, "older": 1, "confidence": 0.8}]}
When link_supersedes([d1, a1, d2, d3, d4], model="m", call=stub) is called
Then the stub was called once with (LINK_PROMPT, '1. Include LCD | "we add an LCD"\n2. advanced chip | "advanced chip"\n3. Remove LCD | "the LCD goes"', LINK_SCHEMA)
  and keywords model="m" and cache_dir=None
And it returns exactly one fact: kind "relationship", entity_type "decision", entity_name "Remove LCD", relation "supersedes",
  target_type "decision", target_name "Include LCD", with d4's evidence except confidence 0.9

When link_supersedes([d1, a1], model="m", call=stub) is called
Then it returns [] and the stub was not called again
And LINK_PROMPT starts with "The numbered lines are decisions from one source"
```
