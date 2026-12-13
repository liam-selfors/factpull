# hotdocs-criterion: sha256:f4519f4213f19d709eb1d88984bf76f5f7201db78192432ebc2ea52bfaa98362
"""AC-PARTY-002: resolve_parties forms members, links them, and names and identifies parties."""

import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MEMBER_KEYS = ["kind", "member_kind", "member_ref", "source_id", "name", "email"]


def _participants():
    return [
        {"participant_id": "louise.kitchen@enron.com", "display_name": "Louise Kitchen",
         "email": "louise.kitchen@enron.com", "handle": None},
        {"participant_id": "U123", "display_name": "Craig", "email": None, "handle": "craig"},
        {"participant_id": "john.llodra@enron.com", "display_name": "john.llodra@enron.com",
         "email": "john.llodra@enron.com", "handle": None},
    ]


def _entities():
    return [
        {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None},
        {"entity_key": "2", "entity_type": "Person", "name": "Craig", "participant_id": "U123"},
        {"entity_key": "3", "entity_type": "organization", "name": "Central Maine Power", "participant_id": None},
        {"entity_key": "4", "entity_type": "decision", "name": "Ship", "participant_id": None},
        {"entity_key": "5", "entity_type": "person", "name": "John J. Llodra", "participant_id": None},
    ]


def _tables():
    return [
        {"source_id": "sources/people.csv", "entity": "people", "columns": ["name", "email", "company"],
         "rows": [["Kitchen, Louise", "louise.kitchen@enron.com", "Enron Corp."],
                  ["Llodra, John", "john.llodra@enron.com", "Enron"],
                  ["Ader, Jeff", None, None],
                  ["Craig", None, None]]},
        {"source_id": "sources/deals.csv", "entity": "deals", "columns": ["deal", "counterparty"],
         "rows": [["CMP", "Central Maine Power Company"]]},
    ]


def _member_refs(party):
    return [field(m, "member_ref") for m in field(party, "members")]


def _member_as_dict(member):
    return {k: field(member, k) for k in MEMBER_KEYS}


def test_ac_party_002_members_linking_and_parties():
    build = party_resolver.resolve_parties(_participants(), _entities(), _tables())
    parties = list(field(build, "parties"))

    assert len(parties) == 7
    assert [field(p, "kind") for p in parties] == [
        "person", "person", "person", "person", "organization", "organization", "person",
    ]

    first = parties[0]
    assert field(first, "party_id") == "p3eeaae5fe1d7"
    assert field(first, "name") == "Louise Kitchen"
    assert field(first, "email") == "louise.kitchen@enron.com"
    assert [_member_as_dict(m) for m in field(first, "members")] == [
        {"kind": "person", "member_kind": "participant", "member_ref": "louise.kitchen@enron.com",
         "source_id": None, "name": "Louise Kitchen", "email": "louise.kitchen@enron.com"},
        {"kind": "person", "member_kind": "table_row", "member_ref": "people:1",
         "source_id": "sources/people.csv", "name": "Kitchen, Louise", "email": "louise.kitchen@enron.com"},
    ]

    second = parties[1]
    assert field(second, "party_id") == "p7cb2df5c4940"
    assert field(second, "name") == "Craig"
    assert _member_refs(second) == ["U123", "2"]

    third = parties[2]
    assert field(third, "party_id") == "pb97297dc73fb"
    assert field(third, "name") == "John J. Llodra"
    assert field(third, "email") == "john.llodra@enron.com"
    assert _member_refs(third) == ["john.llodra@enron.com", "5", "people:2"]

    assert _member_refs(parties[3]) == ["1", "people:3"]

    fifth = parties[4]
    assert field(fifth, "name") == "Central Maine Power Company"
    assert _member_refs(fifth) == ["3", "deals:1:org"]

    sixth = parties[5]
    assert field(sixth, "party_id") == "pb2a95d67a267"
    assert field(sixth, "name") == "Enron Corp."
    assert _member_refs(sixth) == ["people:1:org", "people:2:org"]

    assert _member_refs(parties[6]) == ["people:4"]