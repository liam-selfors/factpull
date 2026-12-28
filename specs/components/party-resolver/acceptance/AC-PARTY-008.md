# AC-PARTY-008

Covers: R-PARTY-002
Kind: generated-test

```gherkin
Given h(s) is "p" followed by the first 12 hex characters of the SHA-256 of the string s
And tables [{"source_id": "sources/contracts.csv", "entity": "contracts", "columns": ["contract_id", "owner"],
  "rows": [["ALD-1", "Omar"], ["BRK-2", "Omar"]]}] (owner is a people column)
When resolve_parties([], [], tables) is called
Then it has two person parties named "Omar", with member_refs ["contracts:1:owner"] and ["contracts:2:owner"] and
  party_ids h("person|omar|contracts:1:owner") and h("person|omar|contracts:2:owner"), in that order
And resolving the tables with the two rows in the other order gives the parties the same two ids, each with the row
  that now has that member_ref
Given participants [{"participant_id": "dana@example.com", "display_name": "Dana", "email": "dana@example.com",
  "handle": None}, {"participant_id": "d2@example.org", "display_name": "Dana", "email": "d2@example.org", "handle":
  None}, {"participant_id": "ada@x.com", "display_name": "Ada Lovelace", "email": "ada@x.com", "handle": None}] and
  tables [{"source_id": "sources/t.csv", "entity": "t", "columns": ["task", "owner"], "rows": [["Ship", "Dana"]]}]
When resolve_parties(participants, [], tables) is called
Then it has four parties, and their party_ids are h("person|dana|dana@example.com"), h("person|dana|d2@example.org"),
  h("person|ada lovelace") and h("person|dana|t:1:owner"), in that order: the three named "Dana" are kept apart and
  each gets its own id, and Ada's id, which collides with no other, is the one without a suffix
And the party_ids of every call above are distinct, and each call made twice gives the same ids
```
