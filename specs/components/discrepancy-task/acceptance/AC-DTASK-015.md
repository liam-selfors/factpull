# AC-DTASK-015

Covers: R-DTASK-007
Kind: generated-test

```gherkin
Given a workspace w with an empty .factpull/ledger directory, whose DuckDB file (created by the test, schema main) has:
  observation (observation_id, claim_key, claim_id, source_id, kind, entity_type, entity_name, attribute VARCHAR), kind
    "attribute" and entity_type "contract" unless given, with these rows in order, as (observation_id, claim_key, claim_id,
    source_id, entity_name, attribute): ("o1", "K", "c1", "a.eml", "Alder", "deadline"), ("o2", "K", "c2", "b.eml",
    "Alder", "due_date"), ("o3", "K", "c3", "c.eml", "ALDER", "Due_date"), ("o4", "K", "c4", "d.eml", "Alder", "end"),
    ("o5", "J", "c5", "e.eml", "Brook", "deadline"), ("o6", "E", "c6", "a.eml", "Alder", NULL) of kind "entity" and
    ("o7", "K", "c1", "a.eml", "Alder", "deadline");
  claim (claim_key, group_id, claim_id VARCHAR) with rows ("K", "c1", "c1"), ("J", "g5", "c5") and ("E", "c6", "c6")
And audit.jsonl holding one event: "resolved", value "2026-04-01", for discrepancy-detector
  discrepancy_id("value_conflict", "K")
When main(["correct", "--different", "o2", "c1", "--note", "two dates", "--actor", "person:ann", "--workspace", w],
    now="2026-12-26T10:00:00Z") is called
Then it returns 0 and corrections.jsonl holds one record: action "corrected", at "2026-12-26T10:00:00Z", actor
  "person:ann", note "two dates", verb "different", value None, target {"kind": "link", "source_id": "a.eml", "claims":
  ["c1", "c2"], "labels": ['contract "Alder" deadline (a.eml)', 'contract "Alder" due_date (b.eml)']}, and
  correction_id X = correction_id(<that target>, "different", None, "person:ann")
And stdout is exactly, with X in place,
  'Recorded different X: contract "Alder" deadline (a.eml) and contract "Alder" due_date (b.eml) are different facts. The next build applies it.\n' +
  '  contract "ALDER" Due_date (c.eml) stays with contract "Alder" due_date (b.eml)\n' +
  '  contract "Alder" end (d.eml) stays with contract "Alder" deadline (a.eml)\n' +
  "The decision that the value is 2026-04-01 doesn't carry over.\n"
And audit.jsonl is unchanged

When main(["correct", "--same", "g5", "o1", "--note", "one project", "--actor", "person:ann", "--workspace", w]) is
  called
Then it returns 0, the new record has verb "same" and claims ["c1", "c5"], and stdout's first line is
  'Recorded same <its id>: contract "Alder" deadline (a.eml) and contract "Brook" deadline (e.eml) are one fact. The next build applies it.'
```
