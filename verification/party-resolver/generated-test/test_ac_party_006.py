# hotdocs-criterion: sha256:7d3d99981ac9a280070ed77ed3ef5ee4625000983301415a0847d15470df17b7
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_party_006_people_columns_become_members_and_link(tmp_path):
    participants = [
        {
            "participant_id": "jeff.ader@enron.com",
            "display_name": "Jeff Ader",
            "email": "jeff.ader@enron.com",
            "handle": None,
        }
    ]
    entities = [
        {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}
    ]
    tables = [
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

    # A fresh repo_root with no gen/ directory: dependencies come from the tool's own copy.
    build = party_resolver.resolve_parties(
        participants, entities, tables, repo_root=str(tmp_path)
    )

    parties = field(build, "parties")
    assert len(parties) == 3

    def refs(party):
        return [field(m, "member_ref") for m in field(party, "members")]

    assert refs(parties[0]) == [
        "jeff.ader@enron.com",
        "1",
        "orig:1:originator",
        "orig:1:owner",
    ]
    assert refs(parties[1]) == ["orig:2:originator"]
    assert field(parties[1], "name") == "Wood, George"
    assert refs(parties[2]) == ["orig:2:approved_by"]

    members = {field(m, "member_ref"): m for m in field(parties[0], "members")}

    owner = members["orig:1:owner"]
    assert field(owner, "kind") == "person"
    assert field(owner, "member_kind") == "table_row"
    assert field(owner, "source_id") == "sources/orig.csv"
    assert field(owner, "name") is None
    assert field(owner, "email") == "jeff.ader@enron.com"

    originator = members["orig:1:originator"]
    assert field(originator, "name") == "Ader, Jeff"
    assert field(originator, "email") is None