# AC-CPIPE-016

Covers: R-CPIPE-009
Kind: generated-test

```gherkin
Given two sources (types.SimpleNamespace, application/mbox) of one message each: "sources/a.mbox" (content_hash "ha"),
    from "Ada <a@x.org>", dated 4 Mar 2024 10:00:00 +0000, saying "Project Alpha cost is 2000."; and "sources/b.mbox"
    (content_hash "hb"), from "Bo <b@x.org>", dated 5 Mar 2024 10:00:00 +0000, saying "Project Alpha cost is 1000.",
  an empty ledger directory led, and a stub call that returns, when the schema requires "facts", one fact per match of
    "(Project Alpha) (cost) is (\d+)" in its prompt: {"kind": "attribute", "entity_type": "project", "entity_name": <1>,
    "attribute": <2>, "value": <3>, "value_type": "integer", "quote": <the match>, "confidence": 0.9}; and otherwise an
    empty list for each key the schema requires
And BUILD(now) = build_conversations(<both>, model="m", call=stub, passes=1, ledger_dir=led, now=now)
When BUILD("2026-12-20T10:00:00Z") is called
Then the "claim" batch has one attribute row, with claim_key K = "attribute|project|project alpha|cost" and current_value
  "1000", and the result ledger's open_by_kind is {"value_conflict": 1}

Given led/corrections.jsonl then holds one correction-ledger record: "x1", at "2026-12-20T10:30:00Z", action "corrected",
  actor "person:ann", note "two projects named Alpha", verb "different", value None, target {"kind": "link", "source_id":
  "sources/a.mbox", "claims": sorted([P, Q]), "labels": ["a", "b"]}, with P and Q the claim IDs that led/claims.jsonl
  gives a.mbox's and b.mbox's observation
When BUILD("2026-12-20T11:00:00Z") is called
Then the claim batch has two attribute rows: K + "|not:" + Q with current_value "2000" and group_id P, and K + "|not:" +
  P with current_value "1000" and group_id Q
And the result ledger's open is 0, and led/audit.jsonl's last event is "closed" with note "different facts: x1"
And the "project" batch still has one row, "Project Alpha", whose cost is "1000" (a table has one row per name)

Given x1's record is appended again with action "withdrawn"
When BUILD("2026-12-20T12:00:00Z") is called
Then the claim batch has the first build's one attribute row, and open_by_kind is {"value_conflict": 1} again
```
