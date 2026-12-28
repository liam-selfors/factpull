# hotdocs-criterion: sha256:b97eb38b01285ffb54816ba7385f42d0170c276f68cfca79c34d63d2bd35accd
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_party_007_document_and_audio_participants_are_not_members(tmp_path):
    participants = [
        {"participant_id": "document:sources/a.pdf", "display_name": "document", "email": None, "handle": None},
        {"participant_id": "document:sources/b.html", "display_name": "document", "email": None, "handle": None},
        {"participant_id": "audio:sources/c.ogg", "display_name": "speaker", "email": None, "handle": None},
        {"participant_id": "ada@x.com", "display_name": "Ada Lovelace", "email": "ada@x.com", "handle": None},
    ]
    entities = [
        {"entity_key": "1", "entity_type": "person", "name": "Ada Lovelace", "participant_id": None},
    ]

    build = party_resolver.resolve_parties(participants, entities, [], repo_root=str(tmp_path))

    parties = list(field(build, "parties"))
    assert len(parties) == 1, parties

    party = parties[0]
    assert field(party, "kind") == "person"
    assert field(party, "name") == "Ada Lovelace"
    members = list(field(party, "members"))
    assert [field(m, "member_ref") for m in members] == ["ada@x.com", "1"]

    for p in parties:
        for m in field(p, "members"):
            ref = field(m, "member_ref")
            assert not str(ref).startswith("document:"), ref
            assert not str(ref).startswith("audio:"), ref