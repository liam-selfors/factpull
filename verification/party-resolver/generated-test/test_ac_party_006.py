# hotdocs-criterion: sha256:f1355e6c1b493819dfb345e2cd56258ac58913d97bad476ac22165cebf6201bb
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PARTICIPANTS = [
    {
        "participant_id": "jeff.ader@enron.com",
        "display_name": "Jeff Ader",
        "email": "jeff.ader@enron.com",
        "handle": None,
    }
]

ENTITIES = [
    {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}
]

TABLES = [
    {
        "source_id": "sources/orig.csv",
        "entity": "orig",
        "columns": ["deal", "originator", "owner", "approved_by"],
        "rows": [
            ["CMP", "Ader, Jeff", "jeff.ader@enron.com", None],
            ["ICAP", "Wood, George", None, "Kitchen, Louise"],
        ],
    }
]


def _build():
    return party_resolver.resolve_parties(PARTICIPANTS, ENTITIES, TABLES)


def _member_refs(party):
    return [field(m, "member_ref") for m in field(party, "members")]


def _find_member(parties, ref):
    for party in parties:
        for m in field(party, "members"):
            if field(m, "member_ref") == ref:
                return m
    raise AssertionError("member not found: " + repr(ref))


def test_ac_party_006_parties_and_member_refs():
    build = _build()
    parties = field(build, "parties")
    assert len(parties) == 3

    assert _member_refs(parties[0]) == [
        "jeff.ader@enron.com",
        "1",
        "orig:1:originator",
        "orig:1:owner",
    ]
    assert _member_refs(parties[1]) == ["orig:2:originator"]
    assert field(parties[1], "name") == "Wood, George"
    assert _member_refs(parties[2]) == ["orig:2:approved_by"]


def test_ac_party_006_table_row_member_fields():
    build = _build()
    parties = field(build, "parties")

    owner = _find_member(parties, "orig:1:owner")
    assert field(owner, "kind") == "person"
    assert field(owner, "member_kind") == "table_row"
    assert field(owner, "source_id") == "sources/orig.csv"
    assert field(owner, "name") is None
    assert field(owner, "email") == "jeff.ader@enron.com"

    originator = _find_member(parties, "orig:1:originator")
    assert field(originator, "name") == "Ader, Jeff"
    assert field(originator, "email") is None