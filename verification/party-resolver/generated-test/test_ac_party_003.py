# hotdocs-criterion: sha256:a82a1beb2896c30d6cadcfe5e7967311c828e2a28a28f66a57321b12074a67c9
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


ENTITIES = [
    {"entity_key": "1", "entity_type": "person", "name": "George Wood", "participant_id": None},
    {"entity_key": "2", "entity_type": "person", "name": "Woody", "participant_id": None},
    {"entity_key": "3", "entity_type": "organization", "name": "CMP", "participant_id": None},
    {"entity_key": "4", "entity_type": "person", "name": "Dave Duran", "participant_id": None},
]

RESPONSE = {
    "groups": [
        {"members": [2, 1], "confidence": 0.9},
        {"members": [3, 4], "confidence": 0.95},
        {"members": [4, 1], "confidence": 0.85},
        {"members": [4, 9], "confidence": 0.9},
        {"members": [2, 4], "confidence": 0.5},
    ]
}


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"groups": [{"members": list(g["members"]), "confidence": g["confidence"]}
                           for g in RESPONSE["groups"]]}

    return stub, calls


def entities():
    return [dict(e) for e in ENTITIES]


def test_merge_call_and_grouping():
    stub, calls = make_stub()
    build = party_resolver.resolve_parties([], entities(), [], model="m", call=stub, cache_dir="c")

    expected_prompt = (
        "1. person: George Wood | names: George Wood | emails: \n"
        "2. person: Woody | names: Woody | emails: \n"
        "3. organization: CMP | names: CMP | emails: \n"
        "4. person: Dave Duran | names: Dave Duran | emails: "
    )
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (party_resolver.MERGE_PROMPT, expected_prompt, party_resolver.MERGE_SCHEMA)
    assert kwargs == {"model": "m", "cache_dir": "c"}

    parties = field(build, "parties")
    assert len(parties) == 3
    assert field(parties[0], "name") == "George Wood"
    assert [field(m, "member_ref") for m in field(parties[0], "members")] == ["1", "2"]
    assert field(parties[1], "name") == "CMP"
    assert field(parties[2], "name") == "Dave Duran"


def test_no_model_does_not_call():
    stub, calls = make_stub()
    build = party_resolver.resolve_parties([], entities(), [], call=stub)
    assert calls == []
    assert len(field(build, "parties")) == 4


def test_single_party_does_not_call():
    stub, calls = make_stub()
    build = party_resolver.resolve_parties([], [dict(ENTITIES[0])], [], model="m", call=stub)
    assert calls == []
    assert len(field(build, "parties")) == 1