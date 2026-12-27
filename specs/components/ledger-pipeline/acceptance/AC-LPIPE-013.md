# AC-LPIPE-013

Covers: R-LPIPE-007
Kind: generated-test

```gherkin
Given the extractions, directory d and correction record of AC-LPIPE-012
When both of its record_and_detect calls are made, in order
Then the first call's fact_corrections is [[None], [None]]
And the second call's fact_corrections is [[None], [{"correction_id": "x1", "actor": "person:liam",
  "at": "2026-12-26T11:00:00Z", "value": "1000"}]]
```
