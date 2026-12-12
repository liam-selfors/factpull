# AC-PARTY-003

Covers: R-PARTY-002
Kind: generated-test

```gherkin
Given no participants or tables, entities (participant_id None) {"entity_key": "1", "entity_type": "person", "name": "George Wood"},
    {"entity_key": "2", "entity_type": "person", "name": "Woody"}, {"entity_key": "3", "entity_type": "organization", "name": "CMP"}
    and {"entity_key": "4", "entity_type": "person", "name": "Dave Duran"},
  and a stub call that records its arguments and returns {"groups": [{"members": [2, 1], "confidence": 0.9},
    {"members": [3, 4], "confidence": 0.95}, {"members": [4, 1], "confidence": 0.85}, {"members": [4, 9], "confidence": 0.9},
    {"members": [2, 4], "confidence": 0.5}]}
When resolve_parties([], entities, [], model="m", call=stub, cache_dir="c") is called
Then the stub was called once, as stub(MERGE_PROMPT, prompt, MERGE_SCHEMA, model="m", cache_dir="c"), with prompt exactly
  "1. person: George Wood | names: George Wood | emails: \n2. person: Woody | names: Woody | emails: \n3. organization: CMP | names: CMP | emails: \n4. person: Dave Duran | names: Dave Duran | emails: "
And there are 3 parties: the first named "George Wood" with member_refs ["1", "2"], then "CMP", then "Dave Duran"

When resolve_parties([], entities, [], call=stub) is called with a fresh stub and no model
Then the stub is not called and there are 4 parties

When resolve_parties([], [the first entity], [], model="m", call=stub) is called with a fresh stub
Then the stub is not called and there is 1 party
```
