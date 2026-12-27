# AC-PARTY-002

Covers: R-PARTY-002
Kind: generated-test

```gherkin
Given participants P1 {"participant_id": "louise.kitchen@enron.com", "display_name": "Louise Kitchen", "email": "louise.kitchen@enron.com",
    "handle": None}, P2 {"participant_id": "U123", "display_name": "Craig", "email": None, "handle": "craig"} and
    P3 {"participant_id": "john.llodra@enron.com", "display_name": "john.llodra@enron.com", "email": "john.llodra@enron.com", "handle": None},
  entities (participant_id None unless stated) {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader"},
    {"entity_key": "2", "entity_type": "Person", "name": "Craig", "participant_id": "U123"},
    {"entity_key": "3", "entity_type": "organization", "name": "Central Maine Power"},
    {"entity_key": "4", "entity_type": "decision", "name": "Ship"} and {"entity_key": "5", "entity_type": "person", "name": "John J. Llodra"},
  and tables {"source_id": "sources/people.csv", "entity": "people", "columns": ["name", "email", "company"], "rows":
    [["Kitchen, Louise", "louise.kitchen@enron.com", "Enron Corp."], ["Llodra, John", "john.llodra@enron.com", "Enron"],
     ["Ader, Jeff", None, None], ["Craig", None, None]]} and
    {"source_id": "sources/deals.csv", "entity": "deals", "columns": ["deal", "counterparty"], "rows": [["CMP", "Central Maine Power Company"]]}
When resolve_parties(participants, entities, tables) is called
Then it has 7 parties, of kinds person, person, person, person, organization, organization and person, in that order
And the first party has party_id "p3eeaae5fe1d7", name "Louise Kitchen", email "louise.kitchen@enron.com" and members
  [{"kind": "person", "member_kind": "participant", "member_ref": "louise.kitchen@enron.com", "source_id": None,
    "name": "Louise Kitchen", "email": "louise.kitchen@enron.com"}, {"kind": "person", "member_kind": "table_row",
    "member_ref": "people:1", "source_id": "sources/people.csv", "name": "Kitchen, Louise", "email": "louise.kitchen@enron.com"}]
And the second party has name "Craig", member_refs ["U123", "2"] and party_id "p" + the first 12 hex characters of
  the SHA-256 of "person|craig|2" (it shares the name key with the seventh, so both ids name a member)
And the third has party_id "pb97297dc73fb", name "John J. Llodra", email "john.llodra@enron.com" and member_refs
  ["john.llodra@enron.com", "5", "people:2"]
And the fourth has member_refs ["1", "people:3"]; the fifth has name "Central Maine Power Company" and member_refs ["3", "deals:1:org"];
  the sixth has party_id "pb2a95d67a267", name "Enron Corp." and member_refs ["people:1:org", "people:2:org"];
  and the seventh has member_refs ["people:4"] and party_id "p" + the first 12 hex characters of the SHA-256 of
  "person|craig|people:4"
```
