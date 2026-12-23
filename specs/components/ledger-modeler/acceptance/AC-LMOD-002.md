# AC-LMOD-002

Covers: R-LMOD-002
Kind: generated-test

```gherkin
Given a ledger (types.SimpleNamespace) whose runs are r1 {"run_id": "r1", "kind": "extract", "source_id": "s", "content_hash": "h",
    "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "d1", "started_at": "2026-12-09T10:00:00Z"} and r2 (the same
    with run_id "r2", pass_no 2, output_digest "d2", started_at "2026-12-09T10:00:01Z"),
  whose observations (facts as fp-records to_dict dicts, fields not named None) are
    o1 run r1, claim_key "a|c", message_id "m1": attribute decision "Case thickness" attribute "value" value "2.5 cm"
       value_type "string", evidence source_id "s", location start 3 end 9, quote "2.5 cm", confidence 0.9;
    o2 run r2, claim_key "a|c", message_id None: the same fact with value "3 cm", location start 20 end 24, quote "3 cm", confidence 0.8;
    o3 run r1, claim_key "e|y", message_id "m2": entity risk "Yellow", location start 30 end 36, quote "yellow", confidence 0.6,
  and whose one event is {"event_id": "e1", "at": "2026-12-09T10:00:02Z", "discrepancy_id": "x9", "action": "closed",
    "actor": "rule:detector", "note": "no longer observed", "value": None, "fingerprint": None}
And a detection (types.SimpleNamespace) whose claims are
    c1 claim_key "a|c", kind "attribute", entity_type "decision", entity_name "Case thickness", subject "value", target_name None,
       current_value "2.5 cm", support 2, runs 2, first_seen "2026-12-09T10:00:00Z", last_seen "2026-12-09T10:00:01Z";
    c2 claim_key "e|y", kind "entity", entity_type "risk", entity_name "Yellow", subject None, target_name None,
       current_value "true", support 1, runs 2, first_seen and last_seen "2026-12-09T10:00:00Z",
  whose values are ("a|c", "2.5 cm", 1, "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z") and ("a|c", "3 cm", 1,
    "2026-12-09T10:00:01Z", "2026-12-09T10:00:01Z"), and whose discrepancies are
    dd1 kind "value_conflict", claim_key "a|c", status "open", values ["2.5 cm", "3 cm"], observation_ids ["o1", "o2"],
        source_ids ["s"], suggested_check "Resolve.", opened_at "2026-12-09T11:00:00Z";
    dd2 kind "unstable", claim_key "e|y", status "accepted", values ["true"], observation_ids ["o3"], source_ids ["s"],
        suggested_check "Confirm.", opened_at None
When model_ledger(ledger, detection) is called
Then the observation rows are ["o1", "r1", "a|c", "s", "m1", "attribute", "decision", "Case thickness", "value", "2.5 cm", None, None,
  None, "2.5 cm", "chars 3-9", "0.9", None], then o2's row ending "3 cm", "chars 20-24", "0.8", None, then ["o3", "r1", "e|y",
  "s", "m2", "entity", "risk", "Yellow", None, None, None, None, None, "yellow", "chars 30-36", "0.6", None]
And the claim rows are ["a|c", "attribute", "decision", "Case thickness", "value", None, "2.5 cm", "2", "2", "2026-12-09T10:00:00Z",
  "2026-12-09T10:00:01Z", None] and ["e|y", "entity", "risk", "Yellow", None, None, "true", "1", "2", "2026-12-09T10:00:00Z",
  "2026-12-09T10:00:00Z", None], and the claim_value rows are exactly ["a|c", "2.5 cm", "1", "2026-12-09T10:00:00Z",
  "2026-12-09T10:00:00Z"], ["a|c", "3 cm", "1", "2026-12-09T10:00:01Z", "2026-12-09T10:00:01Z"] and
  ["e|y", "Yellow", "1", "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z"]
And the discrepancy rows are ["dd1", "value_conflict", "a|c", "open", "2.5 cm / 3 cm", "s", "Resolve.", "2026-12-09T11:00:00Z"]
  and ["dd2", "unstable", "e|y", "accepted", "true", "s", "Confirm.", None]
And the discrepancy_observation rows are ["dd1", "o1"], ["dd1", "o2"] and ["dd2", "o3"]
And the audit_event rows are [["e1", "2026-12-09T10:00:02Z", "x9", "closed", "rule:detector", "no longer observed", None, None]]
And there are no claim_join rows, and the open_discrepancy rows are exactly [["dd1", "value_conflict", "decision", "Case thickness", "value", None, "2.5 cm",
  "2.5 cm / 3 cm", "2", "2", "Resolve.", "s [message m1]: \"2.5 cm\"\ns [chars 20-24]: \"3 cm\"", "2026-12-09T11:00:00Z"]]
```
