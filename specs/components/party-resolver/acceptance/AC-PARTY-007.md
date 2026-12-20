# AC-PARTY-007

Covers: R-PARTY-002
Kind: generated-test

```gherkin
Given participants {"participant_id": "document:sources/a.pdf", "display_name": "document", "email": None, "handle": None},
    {"participant_id": "document:sources/b.html", "display_name": "document", "email": None, "handle": None},
    {"participant_id": "audio:sources/c.ogg", "display_name": "speaker", "email": None, "handle": None} and
    {"participant_id": "ada@x.com", "display_name": "Ada Lovelace", "email": "ada@x.com", "handle": None}
  and entities [{"entity_key": "1", "entity_type": "person", "name": "Ada Lovelace", "participant_id": None}]
When resolve_parties(participants, entities, []) is called
Then it has exactly 1 party, of kind person, named "Ada Lovelace", with member_refs ["ada@x.com", "1"]
And no member of any party has a member_ref starting with "document:" or "audio:"
```
