# AC-CPIPE-017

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
And BUILD(now) = build_conversations([source], model="m", call=stub, passes=1, ledger_dir=led, now=now), and P and Q
  the claim IDs that the first build's "claim" batch gives Project Alpha's and Brook's attribute rows
When BUILD("2026-12-20T10:00:00Z") is called
And led/corrections.jsonl then gets one correction-ledger record x2 by "person:ann" at "2026-12-20T10:30:00Z", note "n",
  action "corrected", verb "source_wrong", value "1500", target {"kind": "statement", "source_id": "sources/box.mbox",
  "message_id": <Brook's observation's message_id>, "quote": "Brook budget is 1000", "stated_value": "1000",
  "entity_name": "Brook", "attribute": "budget", "entity_type": None}, and BUILD("2026-12-20T11:00:00Z") gives R2
And then a record x1 by "person:ann" at "2026-12-20T11:30:00Z", note "n", action "corrected", verb "same", value None,
  target {"kind": "link", "source_id": "sources/box.mbox", "claims": sorted([P, Q]), "labels": ["a", "b"]} is added,
  and BUILD("2026-12-20T12:00:00Z") is called
And then x1's record is appended again with action "withdrawn" and at "2026-12-20T12:30:00Z", and
  BUILD("2026-12-20T13:00:00Z") gives R4
Then R4's "claim" batch rows equal R2's, in the same order, apart from the cells of its first_seen and last_seen fields
And R4's "project" batch rows and their provenance rows equal R2's
And R4's ledger corrections hold x2 "applied" and x1 "withdrawn"
(merge, correct, build, undo, build gives back exactly what each side had)
```
