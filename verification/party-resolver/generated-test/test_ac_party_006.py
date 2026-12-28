# hotdocs-criterion: sha256:fe6ee902d1edd57bb923f5c66f06604f834915e6554128283f44dbdbd0f8e643
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _inputs():
    participants = [
        {"participant_id": "jeff.ader@enron.com", "display_name": "Jeff Ader",
         "email": "jeff.ader@enron.com", "handle": None},
    ]
    entities = [
        {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None},
    ]
    tables = [
        {"source_id": "sources/orig.csv", "entity": "orig",
         "columns": ["deal", "originator", "owner", "approved_by"],
         "rows": [["CMP", "Ader, Jeff", "jeff.ader@enron.com", None],
                  ["ICAP", "Wood, George", None, "Kitchen, Louise"]]},
    ]
    return participants, entities, tables


def _refs(party):
    return [field(m, "member_ref") for m in field(party, "members")]


def _member(parties, ref):
    for party in parties:
        for m in field(party, "members"):
            if field(m, "member_ref") == ref:
                return m
    raise AssertionError("member not found: " + ref)


def test_ac_party_006_table_people_columns_become_members_and_link():
    participants, entities, tables = _inputs()
    build = party_resolver.resolve_parties(participants, entities, tables)
    parties = list(field(build, "parties"))

    assert len(parties) == 3
    assert _refs(parties[0]) == ["jeff.ader@enron.com", "1", "orig:1:originator", "orig:1:owner"]
    assert _refs(parties[1]) == ["orig:2:originator"]
    assert field(parties[1], "name") == "Wood, George"
    assert _refs(parties[2]) == ["orig:2:approved_by"]

    owner = _member(parties, "orig:1:owner")
    assert field(owner, "kind") == "person"
    assert field(owner, "member_kind") == "table_row"
    assert field(owner, "source_id") == "sources/orig.csv"
    assert field(owner, "name") is None
    assert field(owner, "email") == "jeff.ader@enron.com"

    originator = _member(parties, "orig:1:originator")
    assert field(originator, "name") == "Ader, Jeff"
    assert field(originator, "email") is None