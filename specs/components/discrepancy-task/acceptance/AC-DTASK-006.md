# AC-DTASK-006

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a workspace w whose DuckDB file (created by the test, schema main) has:
  extraction_run (run_id, source_id, pass_no BIGINT, started_at TIMESTAMPTZ, other columns VARCHAR) with rows
    ("ra", "a.eml", 1, 2026-12-20 10:00:00+00) and ("rb", "b.eml", 1, 2026-12-20 10:00:00+00);
  observation (observation_id, run_id, claim_key, source_id, message_id, kind, entity_type, entity_name, attribute, value,
    quote, claim_id VARCHAR) with rows
    ("oa", "ra", "attribute|contract|alder|value", "a.eml", "m1", "attribute", "contract", "Alder", "value", "1000",
     "Alder is 1,000.", "c0") and
    ("ob", "rb", "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract", "Alder", "value", "10,000",
     "The Alder contract is 10,000.", "c1");
  message (message_id, sender, sent_at VARCHAR) with rows ("m1", "ann", "2026-01-05") and ("m2", "bo", "2026-01-07")
  and an empty .factpull/ledger directory
When main(["correct", "alder", "Value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w],
    now="2026-12-26T10:00:00Z") is called
Then it returns 0, corrections.jsonl holds one record with actor default_actor(), verb "source_wrong", value "1000",
  and target {"kind": "statement", "source_id": "b.eml", "message_id": "m2", "quote": "The Alder contract is 10,000.",
  "stated_value": "10,000", "entity_name": "Alder", "attribute": "value", "entity_type": None} (oa already says 1000)
And stdout is 'Recorded source_wrong <its id>: b.eml "The Alder contract is 10,000." now reads 1000. The next build
  applies it.\n'
When the same call is made again
Then stdout is "Already recorded: <its id>.\n" and corrections.jsonl still holds one record
When main(["correct", "Alder", "value", "1200", "--source-wrong", "--note", "amended", "--workspace", w]) is called
Then it returns 1, nothing is appended, and stdout lists oa and ob, each with its source, sender, sent_at and quote,
  then "Name one: factpull correct --id oa ..."
When main(["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", w]) is called
    (the same actor, the same statement, another value)
Then corrections.jsonl gains a "withdrawn" record for the first id and then a "corrected" record with value "1500"
When main(["correct", "Aldr", "value", "1000", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stderr is 'factpull: no statement of value for "Aldr"; closest: Alder\n'
When main(["correct", "--id", "ob", "--note", "x", "--workspace", w], ask=lambda q: "3") is called
Then it records verb "not_a_fact" with value None
When main(["correct", "--id", "ob", "--note", "x", "--workspace", w], ask=None) is called with stdin not a terminal
Then it returns 3, records nothing, and stderr starts "factpull: say what is wrong: --source-wrong VALUE"
When main(["correct", "--withdraw", <the not_a_fact id>, "--note", "wrong one", "--workspace", w]) is called
Then it returns 0, stdout is "Withdrew <that id>. The next build uses the statement as stated.\n", and the last record
  is "withdrawn" for that id
```
