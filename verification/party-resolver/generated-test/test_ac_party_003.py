# hotdocs-criterion: sha256:53e4769322b18a4619322b9107f706ef726bfe0fcf40943357c7bace0ad9b7b8
import copy

import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


ENTITIES = [
    {"entity_key": "1", "entity_type": "person", "name": "George Wood", "participant_id": None},
    {"entity_key": "2", "entity_type": "person", "name": "Woody", "participant_id": None},
    {"entity_key": "3", "entity_type": "organization", "name": "CMP", "participant_id": None},
    {"entity_key": "4", "entity_type": "person", "name": "Dave Duran", "participant_id": None},
]

REPLY = {
    "groups": [
        {"members": [2, 1], "confidence": 0.9},
        {"members": [3, 4], "confidence": 0.95},
        {"members": [4, 1], "confidence": 0.85},
        {"members": [4, 9], "confidence": 0.9},
        {"members": [2, 4], "confidence": 0.5},
    ]
}

EXPECTED_PROMPT = (
    "1. person: George Wood | names: George Wood | emails: \n"
    "2. person: Woody | names: Woody | emails: \n"
    "3. organization: CMP | names: CMP | emails: \n"
    "4. person: Dave Duran | names: Dave Duran | emails: "
)


def make_stub():
    calls = []

    def stub(*args, **kwargs):
        calls.append((args, dict(kwargs)))
        return copy.deepcopy(REPLY)

    return stub, calls


def test_ac_party_003_model_merge_groups():
    stub, calls = make_stub()
    build = party_resolver.resolve_parties(
        [], copy.deepcopy(ENTITIES), [], model="m", call=stub, cache_dir="c"
    )

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 3
    assert args[0] == party_resolver.MERGE_PROMPT
    assert args[1] == EXPECTED_PROMPT
    assert args[2] == party_resolver.MERGE_SCHEMA
    assert kwargs == {"model": "m", "cache_dir": "c"}

    parties = list(field(build, "parties"))
    assert len(parties) == 3
    assert field(parties[0], "name") == "George Wood"
    assert [field(m, "member_ref") for m in field(parties[0], "members")] == ["1", "2"]
    assert field(parties[1], "name") == "CMP"
    assert field(parties[2], "name") == "Dave Duran"


def test_ac_party_003_no_model_no_call():
    stub, calls = make_stub()
    build = party_resolver.resolve_parties([], copy.deepcopy(ENTITIES), [], call=stub)
    assert calls == []
    assert len(list(field(build, "parties"))) == 4


def test_ac_party_003_single_party_no_call():
    stub, calls = make_stub()
    build = party_resolver.resolve_parties(
        [], [copy.deepcopy(ENTITIES[0])], [], model="m", call=stub
    )
    assert calls == []
    assert len(list(field(build, "parties"))) == 1