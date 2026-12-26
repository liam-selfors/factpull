# AC-DTASK-008

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given the workspace w of AC-DTASK-006, with also:
  an older run ("rb0", "b.eml", 1, 2026-12-19 10:00:00+00) with observation ("ob0", "rb0", <ob's claim_key>, "b.eml",
    "m2", "attribute", "contract", "Alder", "value", "9000", "old", "c1") (not current: rb is later);
  ("oe", "rb", "entity|contract|alder", "b.eml", "m2", "entity", "contract", "Alder", None, None, "Alder", "c5")
    (an entity, not an attribute) and ("ox", "rb", "attribute|contract|brook|value", "b.eml", "m2", "attribute",
    "contract", "Brook", "value", "7", "Brook is 7.", "c6") (another entity);
  ("oz", "rb", "attribute|contract|alder|value", "b.eml", "m9", "attribute", "contract", "Alder", "value", "5", "5 it is.",
    "c1") whose message m9 has no row in message
When main(["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w]) is called
Then it returns 1 and stdout is exactly
  'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n' +
  'ob  b.eml  bo  2026-01-07  "The Alder contract is 10,000."  = 10,000\n' +
  'oz  b.eml  -  -  "5 it is."  = 5\n' +
  'Name one: factpull correct --id oa ...\n'
  (ob0's run is not current, oe is an entity, ox is another entity)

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

Given ob corrected by person:liam (as in AC-DTASK-006)
When main(["correct", "--id", "ob", "1500", "--source-wrong", "--actor", "person:mia", "--note", "y", "--workspace", w])
  is called
Then corrections.jsonl gains one "corrected" record by person:mia and no "withdrawn" record (only the same person's own
  correction is replaced)
When main(["correct", "--id", "ob", "1500", "--source-wrong", "--note", "y", "--workspace", w], ask=lambda q: "9") is
  called
Then the verb is taken from --source-wrong and ask is not called
```
