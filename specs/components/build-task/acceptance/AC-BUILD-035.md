# AC-BUILD-035

Covers: R-BUILD-003
Kind: generated-test

```gherkin
Given a workspace w with [model] provider "none" whose sources folder holds only forecast.csv
    ("contract_id,value\nALD-1,10000\n"), and w/.factpull/ledger/corrections.jsonl holding the one line "[1, 2]"
When main(["build", "--workspace", w]) is called with the fake dmt
Then it returns 3, stderr is one line that starts "factpull: " and names corrections.jsonl and line 1, and the fake dmt
  was never run

Given a workspace w2 with [model] provider "none" whose sources folder holds only standup.vtt
    ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"),
  and w2/.factpull/ledger/corrections.jsonl holding one correction-ledger record C: correction_id "x1", at
    "2026-12-26T10:00:00Z", action "corrected", actor "person:ann", note "n", verb "source_wrong", value "1000", target
    {"kind": "statement", "source_id": "sources/standup.vtt", "message_id": "sources/standup.vtt#1", "quote": "q",
    "stated_value": "10000", "entity_name": "Alder", "attribute": "value", "entity_type": None},
  and a DuckDB file that already has the table of correction-ledger entity_type() and every table the conversation model
    names, created by the test from the model that conversation-pipeline build_conversations returns for standup.vtt with
    model None and ledger_dir a fresh temporary directory
And the test replaces correction-ledger's apply with a stub, taking its arguments and any keyword arguments, that returns that module's Applied with the given ledger's
  runs and observations, statuses [status_row(C, "applied", "quote_changed")], notes {} and disputes []
When main(["build", "--workspace", w2]) is called with the fake dmt
Then it returns 0, and the stdout line after "Corrections: 1 applied, 0 not applied, 0 disputed" is
  "  x1 sources/standup.vtt: quote_changed"
```
