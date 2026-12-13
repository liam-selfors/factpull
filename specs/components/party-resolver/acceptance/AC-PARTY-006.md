# AC-PARTY-006

Covers: R-PARTY-002
Kind: generated-test

```gherkin
Given participants [{"participant_id": "jeff.ader@enron.com", "display_name": "Jeff Ader", "email": "jeff.ader@enron.com", "handle": None}],
  entities [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}],
  and tables [{"source_id": "sources/orig.csv", "entity": "orig", "columns": ["deal", "originator", "owner", "approved_by"],
    "rows": [["CMP", "Ader, Jeff", "jeff.ader@enron.com", None], ["ICAP", "Wood, George", None, "Kitchen, Louise"]]}]
When resolve_parties(participants, entities, tables) is called
Then there are 3 parties: the first with member_refs ["jeff.ader@enron.com", "1", "orig:1:originator", "orig:1:owner"],
  then one with member_refs ["orig:2:originator"] and name "Wood, George", then one with member_refs ["orig:2:approved_by"]
And the member "orig:1:owner" has kind "person", member_kind "table_row", source_id "sources/orig.csv", name None and
  email "jeff.ader@enron.com", and the member "orig:1:originator" has name "Ader, Jeff" and email None
```
