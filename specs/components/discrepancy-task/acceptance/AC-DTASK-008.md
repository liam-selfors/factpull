# AC-DTASK-008

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a workspace w with no .factpull/state.json, an empty .factpull/ledger directory, and a DuckDB file (created by
    the test, schema main) with these tables, rows inserted in the order given:
  extraction_run (run_id, source_id VARCHAR, pass_no BIGINT, started_at TIMESTAMPTZ) with rows
    ("ra", "a.eml", 1, 2026-12-20 10:00:00+00), ("rb", "b.eml", 1, 2026-12-20 10:00:00+00) and
    ("rb0", "b.eml", 1, 2026-12-19 10:00:00+00);
  observation (observation_id, run_id, claim_key, source_id, message_id, kind, entity_type, entity_name, attribute,
    value, quote, claim_id VARCHAR) with rows
    ("oa", "ra", "attribute|contract|alder|value", "a.eml", "m1", "attribute", "contract", "Alder", "value", "1000",
     "Alder is 1,000.", "c0"),
    ("ob", "rb", "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract", "Alder", "value", "10,000",
     "The Alder contract is 10,000.", "c1"),
    ("ob0", "rb0", "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract", "Alder", "value", "9000",
     "old", "c1"),
    ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract", "Alder", None, None, "Alder", "c5"),
    ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute", "contract", "Brook", "value", "7",
     "Brook is 7.", "c6") and
    ("oz", "rb", "attribute|contract|alder|value", "b.eml", "m9", "attribute", "contract", "Alder", "value", "5",
     "5 it is.", "c1");
  message (message_id, sender, sent_at VARCHAR) with rows ("m1", "ann", "2026-01-05") and ("m2", "bo", "2026-01-07")
When main(["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stdout is exactly
  'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n' +
  'ob  b.eml  bo  2026-01-07  "The Alder contract is 10,000."  = 10,000\n' +
  'oz  b.eml  -  -  "5 it is."  = 5\n' +
  'Name one: factpull correct --id oa ...\n'

When each of these is called with "--note", "x", "--workspace", w, it returns 3 with the usage line and records nothing:
  ["correct", "--id", "ob", "--source-wrong"] (no VALUE); ["correct", "--id", "ob", "5", "--not-a-fact"] (a VALUE);
  ["correct", "--id", "ob", "5", "6", "--source-wrong"]; ["correct", "Alder"];
  ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml"] (no --quote);
  ["correct", "--missing", "Alder", "x", "1", "--type", "contract", "--source", "a.eml", "--quote", "q", "--misread"];
  ["correct", "--id", "ob", "5", "--source-wrong", "--misread"] (two verbs);
  ["correct", "--id", "ob", "--cell", "t", "k", "c", "5", "--source-wrong"] (two targets)
And main(["correct", "--id", "ob", "5", "--source-wrong", "--workspace", w]) (no --note) returns 3 with the usage line
  and records nothing

When main(["correct", "Brook", "value", "7", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 1, records nothing, and stderr is 'factpull: every statement of value for "Brook" already says 7\n'
When main(["correct", "--id", "nope", "5", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 1, records nothing, and stderr is "factpull: no observation nope\n"
And default_actor() equals "person:" + getpass.getuser()

Given main(["correct", "--id", "ob", "12000", "--source-wrong", "--actor", "person:liam", "--note", "n",
  "--workspace", w], now="2026-12-26T10:00:00Z") has returned 0 (no resolve was ever recorded)
When main(["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia", "--note", "y", "--workspace", w])
  is called
Then corrections.jsonl gains one "corrected" record by person:mia and no "withdrawn" record
When main(["correct", "--id", "ob", "1500", "--source-wrong", "--note", "y", "--workspace", w], ask=lambda q: "9") is
  called
Then the verb is taken from --source-wrong and ask is not called
```
