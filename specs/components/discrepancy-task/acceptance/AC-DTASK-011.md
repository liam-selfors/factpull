# AC-DTASK-011

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a workspace w whose .factpull/ledger/runs.jsonl (fact-ledger form) holds run r1 for "b.eml" (content_hash "hb",
    kind "extraction", model "m", prompt_version "p", pass_no 1, started_at "2026-12-20T10:00:00Z"),
  whose .factpull/state.json is {"b.eml": "hb"},
  whose .factpull/ledger/corrections.jsonl holds one correction-ledger record X: at "2026-12-26T10:00:00Z", action
    "corrected", actor default_actor(), note "per invoice", verb "source_wrong", value "1000", target {"kind":
    "statement", "source_id": "b.eml", "message_id": "m2", "quote": "The Alder contract is 10,000.", "stated_value":
    "10,000", "entity_name": "Alder", "attribute": "value", "entity_type": None}, and correction_id
    correction_id(<that target>, "source_wrong", "1000", default_actor()),
  and whose DuckDB file (created by the test, schema main) has an extraction_run row for r1 and one observation row, as a
    build leaves it: observation_id "ob", run_id "r1", claim_key "attribute|contract|alder|value", source_id "b.eml",
    message_id "m2", kind "attribute", entity_type "contract", entity_name "Alder", attribute "value", value "1000",
    stated_value "10,000", correction_id X's, quote "The Alder contract is 10,000.", claim_id "c1"
When main(["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w]) is called
Then it returns 0, stdout is "Already recorded: <X's correction_id>.\n" and corrections.jsonl still holds one record
When main(["correct", "Alder", "value", " 1,500 ", "--source-wrong", "--note", "amended", "--workspace", w]) is called
Then it returns 0 and corrections.jsonl gains a "withdrawn" record for X and a "corrected" record whose value is "1,500"
  and whose target equals X's (the stated value is what the source says, not what the correction made of it)

Given also a run r2 for "b.eml" like r1 but with pass_no 2, in runs.jsonl and extraction_run, an observation row "ob2"
  (run_id "r2", quote "Alder contract is 10,000", the other columns as ob's), and an empty corrections.jsonl
When main(["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w]) is called
Then it returns 0 and records one correction, whose target's quote is ob's (two quotes of one message are one statement)

Given instead corrections.jsonl holding, in place of X, the same record with target quote "Alder: 10,000", target
  entity_name "ALDER" and the correction_id of that target
When main(["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", w]) is called
Then corrections.jsonl gains a "withdrawn" record for that correction, then a "corrected" one (they are about one
  statement)

When main is called with ["correct", "--id", "ob", "  ", "--source-wrong", "--note", "x", "--workspace", w] and with
  ["correct", "--id", "ob", "5", "--source-wrong", "--note", " ", "--workspace", w]
Then each returns 3 with the usage line on stderr and records nothing
```
