# AC-DISC2-023

Covers: R-DISC2-008
Kind: generated-test

```gherkin
Given run dicts (fact-ledger form, kind "extraction" unless stated, pass_no 1):
  r0 for "b.eml" with content_hash "h10", model "m", prompt_version "p0", started_at "2026-12-20T09:00:00Z";
  r1 for "b.eml" with content_hash "h10", model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z";
  r2 for "b.eml" with content_hash "h12", model "m", prompt_version "p", started_at "2026-12-20T11:00:00Z";
  rc of kind "correction" for "b.eml" with content_hash "h10", model None, prompt_version None, started_at
    "2026-12-20T12:00:00Z";
  ra for "a.eml" with content_hash "ha", model "m", prompt_version "p", started_at "2026-12-20T10:00:00Z"
When active_runs([r0, r1, r2, rc, ra], {"b.eml": "h10", "a.eml": "ha"}) is called
Then it returns {"r1", "rc", "ra"} (b.eml went back to its earlier version: r2 is not current, and r0 was read with
  another prompt)
When active_runs([r0, r1, r2, rc, ra], {"b.eml": "h12"}) is called
Then it returns {"r2"}
When active_runs([], {}) is called
Then it returns set()
```
