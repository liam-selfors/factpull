# hotdocs-criterion: sha256:b81a9576a670c14a79d9186698df97056772bc43463d08822e75294913d03ff9
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _participant():
    return {
        "participant_id": "louise.kitchen@enron.com",
        "display_name": "Louise Kitchen",
        "email": "louise.kitchen@enron.com",
        "handle": None,
    }


def _table():
    return {
        "source_id": "sources/people.csv",
        "entity": "people",
        "columns": ["name", "email", "company"],
        "rows": [["Kitchen, Louise", "louise.kitchen@enron.com", "Enron Corp."]],
    }


def _build():
    return party_resolver.resolve_parties([_participant()], [], [_table()], reserved=["party"])


def _entity_types(build):
    model = field(build, "model")
    return list(field(model, "entity_types"))


def _entity(build, name):
    matches = [e for e in _entity_types(build) if field(e, "name") == name]
    assert len(matches) == 1, "expected exactly one entity type named " + repr(name)
    return matches[0]


def _fields(entity):
    return [
        (field(f, "name"), field(f, "type"), field(f, "nullable"))
        for f in field(entity, "fields")
    ]


def _field_named(entity, name):
    for f in field(entity, "fields"):
        if field(f, "name") == name:
            return f
    raise AssertionError("no field " + repr(name))


def _batch(build, entity):
    matches = [b for b in field(build, "batches") if field(b, "entity") == entity]
    assert len(matches) == 1, "expected exactly one batch for " + repr(entity)
    return matches[0]


def test_entity_type_names_and_source_ids():
    build = _build()
    names = [field(e, "name") for e in _entity_types(build)]
    assert names == ["party_2", "party_member"]
    for e in _entity_types(build):
        assert list(field(e, "source_ids")) == ["sources/people.csv"]


def test_party_entity_fields():
    build = _build()
    party = _entity(build, "party_2")
    assert _fields(party) == [
        ("party_id", "string", False),
        ("kind", "string", False),
        ("name", "string", False),
        ("email", "string", True),
        ("members", "bigint", False),
    ]
    assert list(field(party, "primary_key")) == ["party_id"]
    assert list(field(_field_named(party, "kind"), "accepted_values")) == ["person", "organization"]


def test_party_member_entity_fields():
    build = _build()
    member = _entity(build, "party_member")
    assert _fields(member) == [
        ("member_kind", "string", False),
        ("member_ref", "string", False),
        ("party_id", "string", False),
        ("source_id", "string", True),
        ("name", "string", True),
        ("email", "string", True),
    ]
    assert list(field(member, "primary_key")) == ["member_kind", "member_ref"]


def test_single_relationship():
    build = _build()
    rels = list(field(field(build, "model"), "relationships"))
    assert len(rels) == 1
    rel = rels[0]
    assert field(rel, "name") == "party_member_party_id"
    assert field(rel, "from_entity") == "party_member"
    assert list(field(rel, "from_fields")) == ["party_id"]
    assert field(rel, "to_entity") == "party_2"
    assert list(field(rel, "to_fields")) == ["party_id"]
    assert field(rel, "nullable") is False


def test_party_batch_rows():
    build = _build()
    batch = _batch(build, "party_2")
    assert [list(r) for r in field(batch, "rows")] == [
        ["p3eeaae5fe1d7", "person", "Louise Kitchen", "louise.kitchen@enron.com", "2"],
        ["pb2a95d67a267", "organization", "Enron Corp.", None, "1"],
    ]


def test_party_member_batch_rows():
    build = _build()
    batch = _batch(build, "party_member")
    assert [list(r) for r in field(batch, "rows")] == [
        ["participant", "louise.kitchen@enron.com", "p3eeaae5fe1d7", None, "Louise Kitchen",
         "louise.kitchen@enron.com"],
        ["table_row", "people:1", "p3eeaae5fe1d7", "sources/people.csv", "Kitchen, Louise",
         "louise.kitchen@enron.com"],
        ["table_row", "people:1:org", "pb2a95d67a267", "sources/people.csv", "Enron Corp.", None],
    ]


def test_batches_have_no_provenance():
    build = _build()
    batches = list(field(build, "batches"))
    assert len(batches) == 2
    for b in batches:
        assert list(field(b, "provenance")) == []