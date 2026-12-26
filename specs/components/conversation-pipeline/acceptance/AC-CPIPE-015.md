# AC-CPIPE-015

Covers: R-CPIPE-009
Kind: generated-test

```gherkin
Given a source (types.SimpleNamespace) "sources/box.mbox" (application/mbox, content_hash "h") holding two messages from
    "Ada <a@x.org>", with Message-ID <m1@x.org>, dated 4 Mar 2024 10:00:00 +0000 and saying "Project Alpha cost is 2000.",
    and <m2@x.org>, dated 5 Mar 2024 10:00:00 +0000 and saying "Brook budget is 1000.",
  an empty ledger directory led, and a stub call that returns, when the schema requires "facts", one fact per match of
    "(Project Alpha|Brook) (cost|budget) is (\d+)" in its prompt, in order: {"kind": "attribute", "entity_type":
    "project", "entity_name": <1>, "attribute": <2>, "value": <3>, "value_type": "integer", "quote": <the match>,
    "confidence": 0.9}; and otherwise an empty list for each key the schema requires
And BUILD(now) = build_conversations([source], model="m", call=stub, passes=1, ledger_dir=led, now=now)
When BUILD("2026-12-20T10:00:00Z") is called
Then the "claim" batch has an attribute row for each of the two facts, whose claim_id and group_id are the claim IDs P
  (Project Alpha's) and Q (Brook's)

Given led/corrections.jsonl then gets two correction-ledger records by "person:ann" at "2026-12-20T10:30:00Z", note "n",
  action "corrected": "x1", verb "same", value None, target {"kind": "link", "source_id": "sources/box.mbox", "claims":
  sorted([P, Q]), "labels": ["a", "b"]}; and "x2", verb "source_wrong", value "1500", target {"kind": "statement",
  "source_id": "sources/box.mbox", "message_id": <Brook's observation's>, "quote": "Brook budget is 1000",
  "stated_value": "1000", "entity_name": "Brook", "attribute": "budget", "entity_type": None}
When BUILD("2026-12-20T11:00:00Z") is called
Then the claim batch has one attribute row, with claim_key "same|" + "|".join(sorted([P, Q])), group_id P and
  current_value "1500" (Ada said it last), and the "project" batch's cost of "Project Alpha" and budget of "Brook" are
  both "1500"
And the result ledger's corrections have the statuses "applied" for x1 and x2

Given x1's record is appended again with action "withdrawn"
When BUILD("2026-12-20T12:00:00Z") is called
Then the claim batch has the first build's two claim_keys again, with group_ids P and Q and current values "2000" and
  "1500" (the correction stays with Brook's statement)
```
