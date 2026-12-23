# AC-LPIPE-007

Covers: R-LPIPE-001
Kind: generated-test

```gherkin
Given an empty temporary directory d and fact dicts (fp-records to_dict form; evidence source_id "s", quote "q",
    confidence 0.9; other fields None): fa entity decision "jog-dial for volume" (location start 0, end 30) and
    fb entity decision "jog-dial as volume control" (location start 10, end 40),
  and extractions x1 {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fa, None]]}
    and x2 {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fb, None]]}
When record_and_detect([x1, x2], {"s": "h"}, ledger_dir=d/"led", model_name="m", now="2026-12-09T11:00:00Z") is called
Then it returns open 0 and open_by_kind {} (the two passes name one claim, so it is not unstable)
And d/"led"/"claims.jsonl" holds two records, the second with rule "match", and both with the claim_id
  claim-identity claim_id(<the first observation's observation_id>)
And the claim batch has one row, whose claim_key is "entity|decision|jog-dial for volume" and whose claim_id is that id,
  the claim_value batch's values are "jog-dial for volume" and "jog-dial as volume control",
  and the claim_join batch has one row whose wording is "jog-dial as volume control"

When record_and_detect is called again with the same arguments but now "2026-12-09T12:00:00Z"
Then claims.jsonl's bytes are unchanged and the claim batch's row is the same
```
