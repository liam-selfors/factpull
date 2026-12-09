# AC-LPIPE-001

Covers: R-LPIPE-001
Kind: generated-test

```gherkin
Given an empty temporary directory d and fact dicts (fp-records to_dict form; evidence source_id "s", location start 0 end 1,
    quote "q", confidence 0.9; other fields None):
    fy entity risk "Yellow"; fs entity decision "Ship Friday"; fs2 entity decision "ship friday"
  and extractions x1 {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fy, "m1"], [fs, None]]}
    and x2 {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fs2, "m2"]]}
When record_and_detect([x1, x2], {"s": "h"}, ledger_dir=d/"led", model_name="m", now="2026-12-09T11:00:00Z") is called
Then it returns runs_added 2, observations_added 3, open 1, accepted 0, resolved 0 and open_by_kind {"unstable": 1}
And d/"led"/"runs.jsonl" holds two runs, the first with run_id equal to fact-ledger run_id("s", "h", "m", "p", 1,
  output_digest([[fy, "m1"], [fs, None]])), output_digest that digest, content_hash "h", model "m" and started_at "2026-12-09T11:00:00Z"
And observations.jsonl holds three observations, the first with claim_key "entity|risk|yellow" and message_id "m1"
And audit.jsonl holds one event, action "opened", actor "rule:detector"
And the model's first entity type is "extraction_run", and the open_discrepancy batch has one row whose entity_name is "Yellow"

When record_and_detect is called again with the same arguments but now "2026-12-09T12:00:00Z"
Then it returns runs_added 0, observations_added 0 and open 1, and audit.jsonl still holds one event

When record_and_detect([], {}, ledger_dir=d/"led", model_name=None, now="2026-12-09T13:00:00Z") is then called
Then it returns open 0 and open_by_kind {}, and audit.jsonl's last event has action "closed" and at "2026-12-09T13:00:00Z"

When output_digest([]) is called
Then it returns the first 16 hex characters of sha256(b"[]"), and output_digest([["Zoë", None]]) returns "4c0f3eb357951a17"
```
