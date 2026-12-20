# hotdocs-criterion: sha256:015cc1187c55cf4bd08775d415c1b10546bbe5a7b1393f12e6a0ae7df6f00896
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_party_007_document_and_audio_participants_are_not_members():
    participants = [
        {"participant_id": "document:sources/a.pdf", "display_name": "document", "email": None, "handle": None},
        {"participant_id": "document:sources/b.html", "display_name": "document", "email": None, "handle": None},
        {"participant_id": "audio:sources/c.ogg", "display_name": "speaker", "email": None, "handle": None},
        {"participant_id": "ada@x.com", "display_name": "Ada Lovelace", "email": "ada@x.com", "handle": None},
    ]
    entities = [
        {"entity_key": "1", "entity_type": "person", "name": "Ada Lovelace", "participant_id": None},
    ]

    build = party_resolver.resolve_parties(participants, entities, [])

    parties = list(field(build, "parties"))
    assert len(parties) == 1

    party = parties[0]
    assert field(party, "kind") == "person"
    assert field(party, "name") == "Ada Lovelace"
    member_refs = [field(m, "member_ref") for m in field(party, "members")]
    assert member_refs == ["ada@x.com", "1"]

    for p in parties:
        for m in field(p, "members"):
            ref = field(m, "member_ref")
            assert not ref.startswith("document:"), ref
            assert not ref.startswith("audio:"), ref