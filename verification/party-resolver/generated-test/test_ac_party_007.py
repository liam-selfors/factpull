# hotdocs-criterion: sha256:97b26fc52ac9bbfd84ee412b027388319f9a6e2686bc540f5e51a704d56d64fb
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_party_007_document_participants_are_not_members():
    participants = [
        {"participant_id": "document:sources/a.pdf", "display_name": "document", "email": None, "handle": None},
        {"participant_id": "document:sources/b.html", "display_name": "document", "email": None, "handle": None},
        {"participant_id": "ada@x.com", "display_name": "Ada Lovelace", "email": "ada@x.com", "handle": None},
    ]
    entities = [{"entity_key": "1", "entity_type": "person", "name": "Ada Lovelace", "participant_id": None}]

    build = party_resolver.resolve_parties(participants, entities, [])

    parties = field(build, "parties")
    assert len(parties) == 1
    party = parties[0]
    assert field(party, "kind") == "person"
    assert field(party, "name") == "Ada Lovelace"
    members = field(party, "members")
    assert [field(m, "member_ref") for m in members] == ["ada@x.com", "1"]

    for p in parties:
        for m in field(p, "members"):
            assert not str(field(m, "member_ref")).startswith("document:")