# AC-LMOD-006

Covers: R-LMOD-004
Kind: generated-test

```gherkin
Given a ledger (types.SimpleNamespace) with runs r1 (started_at "2026-12-09T10:00:00Z") and r2 ("2026-12-09T11:00:00Z") of
    source "s", no events, and observations (facts as fp-records to_dict dicts, evidence source_id "s")
    q1 run r1, claim_key "e|n", claim_id "c1", group_id "g1": entity answer "use nohup or tmux", location 0-10, quote "use nohup";
    q2 run r2, claim_key "e|n", claim_id "c1": entity answer "Use  tmux", location 40-50, quote "I would use tmux";
    q3 run r2, claim_key "e|n", claim_id "c1": entity answer "use tmux", location 60-70, quote "tmux then";
    q4 run r1, claim_key "r|n", no claim_id: relationship answer "use nohup or tmux" relation "answers" target answer "q",
       location 0-10, quote "use nohup"
  a detection (types.SimpleNamespace) with claims d1 (claim_key "e|n", kind "entity", entity_type "answer", entity_name
    "use nohup or tmux", current_value "true", support 2, runs 2, first_seen "2026-12-09T10:00:00Z", last_seen
    "2026-12-09T11:00:00Z", other fields None) and d2 (the same with claim_key "r|n", kind "relationship", subject "answers"),
    values [("e|n", "true", 3, ...)], no discrepancies,
  and joins [{"observation_id": "q2", "claim_id": "c1", "claim_key": "e|n", "rule": "match", "matched": "q1"},
    {"observation_id": "q3", "claim_id": "c1", "claim_key": "e|n", "rule": "key", "matched": "q2"},
    {"observation_id": "zz", "claim_id": "c1", "claim_key": "e|n", "rule": "match", "matched": "q1"}]
When model_ledger(ledger, detection, joins=joins) is called
Then the claim rows' claim_id cells are "c1" and None, and the observation rows' claim_id cells are "c1", "c1", "c1", None
And the claim rows' group_id cells are "g1" and None (q1 holds group_id "g1"; the other observations hold none)
And the claim_value rows are exactly ["e|n", "use nohup or tmux", "1", "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z"],
  ["e|n", "Use  tmux", "2", "2026-12-09T11:00:00Z", "2026-12-09T11:00:00Z"] and
  ["r|n", "use nohup or tmux", "1", "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z"]
And the claim_join rows are exactly [["q2", "q1", "c1", "e|n", "Use  tmux", "use nohup or tmux", "I would use tmux", "use nohup"]]

When model_ledger(ledger, detection, joins=joins, vetoes=[{"rule": "kind", "claim_key": "a|x", "other_claim_key": "a|y",
    "confidence": 0.9}, {"rule": "quote", "claim_key": "a|x", "other_claim_key": "a|y", "confidence": 0.8}]) is called
Then the claim_veto rows are exactly [["a|x", "a|y", "kind", "0.9"]]
```
