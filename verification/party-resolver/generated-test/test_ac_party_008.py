# hotdocs-criterion: sha256:b283bc8c7ccf79fd693e6245575f5504094087e61445075500108b1212e61a1b
import hashlib

import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def h(s):
    return "p" + hashlib.sha256(s.encode("utf-8")).hexdigest()[:12]


def contracts_tables(rows):
    return [
        {
            "source_id": "sources/contracts.csv",
            "entity": "contracts",
            "columns": ["contract_id", "owner"],
            "rows": [list(r) for r in rows],
        }
    ]


def dana_participants():
    return [
        {"participant_id": "dana@example.com", "display_name": "Dana", "email": "dana@example.com", "handle": None},
        {"participant_id": "d2@example.org", "display_name": "Dana", "email": "d2@example.org", "handle": None},
        {"participant_id": "ada@x.com", "display_name": "Ada Lovelace", "email": "ada@x.com", "handle": None},
    ]


def dana_tables():
    return [
        {
            "source_id": "sources/t.csv",
            "entity": "t",
            "columns": ["task", "owner"],
            "rows": [["Ship", "Dana"]],
        }
    ]


def parties_of(build):
    return list(field(build, "parties"))


def ids_of(build):
    return [field(p, "party_id") for p in parties_of(build)]


def member_refs(party):
    return [field(m, "member_ref") for m in field(party, "members")]


def test_ac_party_008_colliding_ids_get_suffixes():
    # Two people called Omar in a people column
    rows = [["ALD-1", "Omar"], ["BRK-2", "Omar"]]
    build1 = party_resolver.resolve_parties([], [], contracts_tables(rows))
    parties1 = parties_of(build1)
    assert len(parties1) == 2
    for p in parties1:
        assert field(p, "kind") == "person"
        assert field(p, "name") == "Omar"
    assert member_refs(parties1[0]) == ["contracts:1:owner"]
    assert member_refs(parties1[1]) == ["contracts:2:owner"]
    expected1 = [h("person|omar|contracts:1:owner"), h("person|omar|contracts:2:owner")]
    assert ids_of(build1) == expected1

    # The rows in the other order: same two ids, each with the row now holding that member_ref
    reversed_rows = [["BRK-2", "Omar"], ["ALD-1", "Omar"]]
    build_rev = party_resolver.resolve_parties([], [], contracts_tables(reversed_rows))
    parties_rev = parties_of(build_rev)
    assert len(parties_rev) == 2
    assert sorted(ids_of(build_rev)) == sorted(expected1)
    by_ref = {}
    for p in parties_rev:
        refs = member_refs(p)
        assert len(refs) == 1
        by_ref[refs[0]] = field(p, "party_id")
        assert field(p, "kind") == "person"
        assert field(p, "name") == "Omar"
    assert by_ref == {
        "contracts:1:owner": h("person|omar|contracts:1:owner"),
        "contracts:2:owner": h("person|omar|contracts:2:owner"),
    }

    # Three people called Dana kept apart, Ada without a suffix
    build2 = party_resolver.resolve_parties(dana_participants(), [], dana_tables())
    parties2 = parties_of(build2)
    assert len(parties2) == 4
    expected2 = [
        h("person|dana|dana@example.com"),
        h("person|dana|d2@example.org"),
        h("person|ada lovelace"),
        h("person|dana|t:1:owner"),
    ]
    assert ids_of(build2) == expected2
    assert [field(p, "name") for p in parties2] == ["Dana", "Dana", "Ada Lovelace", "Dana"]
    for p in parties2:
        assert field(p, "kind") == "person"

    # Every call's party_ids are distinct
    for build in (build1, build_rev, build2):
        ids = ids_of(build)
        assert len(set(ids)) == len(ids)
    assert not (set(ids_of(build1)) & set(ids_of(build2)))

    # Each call made twice gives the same ids
    again1 = party_resolver.resolve_parties([], [], contracts_tables(rows))
    again_rev = party_resolver.resolve_parties([], [], contracts_tables(reversed_rows))
    again2 = party_resolver.resolve_parties(dana_participants(), [], dana_tables())
    assert ids_of(again1) == ids_of(build1)
    assert ids_of(again_rev) == ids_of(build_rev)
    assert ids_of(again2) == ids_of(build2)