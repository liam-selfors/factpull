# AC-PARTY-004

Covers: R-PARTY-003
Kind: generated-test

```gherkin
Given participant {"participant_id": "louise.kitchen@enron.com", "display_name": "Louise Kitchen", "email": "louise.kitchen@enron.com",
    "handle": None}, no entities, and one table {"source_id": "sources/people.csv", "entity": "people",
    "columns": ["name", "email", "company"], "rows": [["Kitchen, Louise", "louise.kitchen@enron.com", "Enron Corp."]]}
When resolve_parties([participant], [], [table], reserved=["party"]) is called
Then the model's entity type names are "party_2" and "party_member", each with source_ids ["sources/people.csv"]
And "party_2" has fields (name, type, nullable) party_id string False, kind string False, name string False, email string True,
  members bigint False, primary_key ["party_id"], and kind's accepted_values ["person", "organization"]
And "party_member" has fields member_kind string False, member_ref string False, party_id string False, source_id string True,
  name string True, email string True, primary_key ["member_kind", "member_ref"]
And the one relationship is party_member_party_id (party_member.party_id -> party_2.party_id), not nullable
And the party batch rows are [["p3eeaae5fe1d7", "person", "Louise Kitchen", "louise.kitchen@enron.com", "2"],
  ["pb2a95d67a267", "organization", "Enron Corp.", None, "1"]]
And the party_member batch rows are [["participant", "louise.kitchen@enron.com", "p3eeaae5fe1d7", None, "Louise Kitchen",
  "louise.kitchen@enron.com"], ["table_row", "people:1", "p3eeaae5fe1d7", "sources/people.csv", "Kitchen, Louise",
  "louise.kitchen@enron.com"], ["table_row", "people:1:org", "pb2a95d67a267", "sources/people.csv", "Enron Corp.", None]]
And every batch has no provenance rows
```
