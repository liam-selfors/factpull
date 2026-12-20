# hotdocs-criterion: sha256:1baaa8931021df6c6fb892fb71a965f2609080db0878aa15154142954e6c35bf
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PARTICIPANT = {
    "participant_id": "louise.kitchen@enron.com",
    "display_name": "Louise Kitchen",
    "email": "louise.kitchen@enron.com",
    "handle": None,
}

TABLE = {
    "source_id": "sources/people.csv",
    "entity": "people",
    "columns": ["name", "email", "company"],
    "rows": [["Kitchen, Louise", "louise.kitchen@enron.com", "Enron Corp."]],
}


def _build():
    return party_resolver.resolve_parties([PARTICIPANT], [], [TABLE], reserved=["party"])


def _entity_types(build):
    model = field(build, "model")
    return {field(et, "name"): et for et in field(model, "entity_types")}


def _fields(et):
    return [
        (field(f, "name"), field(f, "type"), field(f, "nullable"))
        for f in field(et, "fields")
    ]


def _field_by_name(et, name):
    for f in field(et, "fields"):
        if field(f, "name") == name:
            return f
    raise AssertionError("no field " + repr(name))


def _batches(build):
    return {field(b, "entity"): b for b in field(build, "batches")}


def test_entity_type_names_and_source_ids():
    build = _build()
    model = field(build, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert sorted(names) == ["party_2", "party_member"]
    ets = _entity_types(build)
    for name in ("party_2", "party_member"):
        assert list(field(ets[name], "source_ids")) == ["sources/people.csv"]


def test_party_entity_fields():
    ets = _entity_types(_build())
    party = ets["party_2"]
    assert _fields(party) == [
        ("party_id", "string", False),
        ("kind", "string", False),
        ("name", "string", False),
        ("email", "string", True),
        ("members", "bigint", False),
    ]
    assert list(field(party, "primary_key")) == ["party_id"]
    assert list(field(_field_by_name(party, "kind"), "accepted_values")) == ["person", "organization"]


def test_party_member_entity_fields():
    ets = _entity_types(_build())
    member = ets["party_member"]
    assert _fields(member) == [
        ("member_kind", "string", False),
        ("member_ref", "string", False),
        ("party_id", "string", False),
        ("source_id", "string", True),
        ("name", "string", True),
        ("email", "string", True),
    ]
    assert list(field(member, "primary_key")) == ["member_kind", "member_ref"]


def test_relationship():
    model = field(_build(), "model")
    rels = list(field(model, "relationships"))
    assert len(rels) == 1
    rel = rels[0]
    assert field(rel, "name") == "party_member_party_id"
    assert field(rel, "from_entity") == "party_member"
    assert list(field(rel, "from_fields")) == ["party_id"]
    assert field(rel, "to_entity") == "party_2"
    assert list(field(rel, "to_fields")) == ["party_id"]
    assert field(rel, "nullable") is False


def test_party_batch_rows():
    batches = _batches(_build())
    assert sorted(batches) == ["party_2", "party_member"]
    party = batches["party_2"]
    assert list(field(party, "columns")) == ["party_id", "kind", "name", "email", "members"]
    assert list(field(party, "types")) == ["string", "string", "string", "string", "bigint"]
    rows = [list(r) for r in field(party, "rows")]
    assert rows == [
        ["p3eeaae5fe1d7", "person", "Louise Kitchen", "louise.kitchen@enron.com", "2"],
        ["pb2a95d67a267", "organization", "Enron Corp.", None, "1"],
    ]


def test_party_member_batch_rows():
    batches = _batches(_build())
    member = batches["party_member"]
    assert list(field(member, "columns")) == [
        "member_kind", "member_ref", "party_id", "source_id", "name", "email",
    ]
    assert list(field(member, "types")) == ["string"] * 6
    rows = [list(r) for r in field(member, "rows")]
    assert rows == [
        ["participant", "louise.kitchen@enron.com", "p3eeaae5fe1d7", None, "Louise Kitchen",
         "louise.kitchen@enron.com"],
        ["table_row", "people:1", "p3eeaae5fe1d7", "sources/people.csv", "Kitchen, Louise",
         "louise.kitchen@enron.com"],
        ["table_row", "people:1:org", "pb2a95d67a267", "sources/people.csv", "Enron Corp.", None],
    ]


def test_no_provenance_rows():
    for batch in field(_build(), "batches"):
        assert list(field(batch, "provenance")) == []