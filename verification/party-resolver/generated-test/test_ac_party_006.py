# hotdocs-criterion: sha256:a5727068a345bdf626f56939421776a4f130e0f69e4039b9e6867b269ba61dae
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build(tmp_path):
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
    return party_resolver.resolve_parties(participants, entities, tables, repo_root=str(tmp_path))


def _members_by_ref(parties):
    out = {}
    for party in parties:
        for member in field(party, "members"):
            out[field(member, "member_ref")] = member
    return out


def test_ac_party_006_parties_and_member_refs(tmp_path):
    build = _build(tmp_path)
    parties = field(build, "parties")
    assert len(parties) == 3

    refs = [[field(m, "member_ref") for m in field(p, "members")] for p in parties]
    assert refs[0] == ["jeff.ader@enron.com", "1", "orig:1:originator", "orig:1:owner"]
    assert refs[1] == ["orig:2:originator"]
    assert refs[2] == ["orig:2:approved_by"]

    assert field(parties[1], "name") == "Wood, George"


def test_ac_party_006_table_row_member_fields(tmp_path):
    build = _build(tmp_path)
    members = _members_by_ref(field(build, "parties"))

    owner = members["orig:1:owner"]
    assert field(owner, "kind") == "person"
    assert field(owner, "member_kind") == "table_row"
    assert field(owner, "source_id") == "sources/orig.csv"
    assert field(owner, "name") is None
    assert field(owner, "email") == "jeff.ader@enron.com"

    originator = members["orig:1:originator"]
    assert field(originator, "name") == "Ader, Jeff"
    assert field(originator, "email") is None