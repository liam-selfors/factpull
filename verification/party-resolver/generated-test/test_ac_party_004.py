# hotdocs-criterion: sha256:0415d15c3b66b061f25e2f72b95ef34fc119e19da03fbdaa9efa206de6034888
import party_resolver


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build():
    participant = {
        "participant_id": "louise.kitchen@enron.com",
        "display_name": "Louise Kitchen",
        "email": "louise.kitchen@enron.com",
        "handle": None,
    }
    table = {
        "source_id": "sources/people.csv",
        "entity": "people",
        "columns": ["name", "email", "company"],
        "rows": [["Kitchen, Louise", "louise.kitchen@enron.com", "Enron Corp."]],
    }
    return party_resolver.resolve_parties([participant], [], [table], reserved=["party"])


def _entity_types(build):
    model = field(build, "model")
    return list(field(model, "entity_types"))


def _by_name(items, name):
    matches = [item for item in items if field(item, "name") == name]
    assert len(matches) == 1, name
    return matches[0]


def _fields(entity_type):
    return [
        (field(f, "name"), field(f, "type"), field(f, "nullable"))
        for f in field(entity_type, "fields")
    ]


def test_entity_type_names_and_source_ids():
    build = _build()
    types = _entity_types(build)
    assert [field(t, "name") for t in types] == ["party_2", "party_member"]
    for t in types:
        assert list(field(t, "source_ids")) == ["sources/people.csv"]


def test_party_entity_type_fields():
    build = _build()
    party = _by_name(_entity_types(build), "party_2")
    assert _fields(party) == [
        ("party_id", "string", False),
        ("kind", "string", False),
        ("name", "string", False),
        ("email", "string", True),
        ("members", "bigint", False),
    ]
    assert list(field(party, "primary_key")) == ["party_id"]
    kind = _by_name(list(field(party, "fields")), "kind")
    assert list(field(kind, "accepted_values")) == ["person", "organization"]


def test_party_member_entity_type_fields():
    build = _build()
    member = _by_name(_entity_types(build), "party_member")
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


def _batches(build):
    batches = list(field(build, "batches"))
    assert [field(b, "entity") for b in batches] == ["party_2", "party_member"]
    return batches


def test_party_batch_rows():
    build = _build()
    party_batch = _batches(build)[0]
    rows = [list(r) for r in field(party_batch, "rows")]
    assert rows == [
        ["p3eeaae5fe1d7", "person", "Louise Kitchen", "louise.kitchen@enron.com", "2"],
        ["pb2a95d67a267", "organization", "Enron Corp.", None, "1"],
    ]


def test_party_member_batch_rows():
    build = _build()
    member_batch = _batches(build)[1]
    rows = [list(r) for r in field(member_batch, "rows")]
    assert rows == [
        ["participant", "louise.kitchen@enron.com", "p3eeaae5fe1d7", None,
         "Louise Kitchen", "louise.kitchen@enron.com"],
        ["table_row", "people:1", "p3eeaae5fe1d7", "sources/people.csv",
         "Kitchen, Louise", "louise.kitchen@enron.com"],
        ["table_row", "people:1:org", "pb2a95d67a267", "sources/people.csv",
         "Enron Corp.", None],
    ]


def test_batches_have_no_provenance():
    build = _build()
    for batch in _batches(build):
        assert list(field(batch, "provenance")) == []