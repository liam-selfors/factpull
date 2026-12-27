# AC-DTASK-016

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
And RUN(<arguments>) = main(["correct", <arguments>, "--note", "n", "--actor", "person:ann", "--workspace", w])
When each of these is called, it returns 1, prints nothing to stdout, records nothing, and prints to stderr:
  RUN("--same", "o1", "c2"): "factpull: they are already one fact\n";
  RUN("--different", "c1", "c5"): "factpull: they are already separate facts\n";
  RUN("--different", "o1", "o7"): 'factpull: contract "Alder" deadline (a.eml) is one claim; its readings can\'t be
    separated or joined. Correct a statement that is about something else with --not-a-fact\n' (one line);
  RUN("--same", "o1", "nope"): "factpull: no fact nope; name an attribute's observation_id, claim_id or group_id\n";
  RUN("--same", "c1", "c6"): "factpull: no fact c6; name an attribute's observation_id, claim_id or group_id\n"
And RUN("--same", "o1") and RUN("--same", "o1", "o5", "--source-wrong") return 3 with the usage line on stderr

When RUN("--same", "c1", "c5") is called twice
Then corrections.jsonl holds one record X, and the second call prints "Already recorded: <X's id>.\n"
When RUN("--different", "c1", "c5") is then called (before any build, the facts still separate)
Then it returns 0, and corrections.jsonl gains X's "withdrawn" record and then the new one, with verb "different"
When main is called the same way with "--same", "c1", "c5" and actor "person:bo"
Then it returns 0 and corrections.jsonl gains one record (another person's decision is not replaced)
When RUN("--withdraw", <that "different" decision's id>) is called
Then stdout is "Withdrew <that id>. The next build matches those facts without it.\n"
```
