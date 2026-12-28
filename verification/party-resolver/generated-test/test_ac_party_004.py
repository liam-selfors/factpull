# hotdocs-criterion: sha256:a86931a001f4ed0b79aaecee2f1dc1fde312f128f16c59b8e857a825859ab95b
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


def _entity(model, name):
    matches = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(matches) == 1, name
    return matches[0]


def _fields(entity):
    return [
        (field(f, "name"), field(f, "type"), field(f, "nullable"))
        for f in field(entity, "fields")
    ]


def _batch(build, name):
    matches = [b for b in field(build, "batches") if field(b, "entity") == name]
    assert len(matches) == 1, name
    return matches[0]


def test_ac_party_004_entity_type_names_and_sources():
    build = _build()
    model = field(build, "model")
    names = [field(e, "name") for e in field(model, "entity_types")]
    assert sorted(names) == ["party_2", "party_member"]
    for name in ("party_2", "party_member"):
        assert list(field(_entity(model, name), "source_ids")) == ["sources/people.csv"]


def test_ac_party_004_party_entity_fields():
    build = _build()
    party = _entity(field(build, "model"), "party_2")
    assert _fields(party) == [
        ("party_id", "string", False),
        ("kind", "string", False),
        ("name", "string", False),
        ("email", "string", True),
        ("members", "bigint", False),
    ]
    assert list(field(party, "primary_key")) == ["party_id"]
    kind = [f for f in field(party, "fields") if field(f, "name") == "kind"][0]
    assert list(field(kind, "accepted_values")) == ["person", "organization"]


def test_ac_party_004_party_member_entity_fields():
    build = _build()
    member = _entity(field(build, "model"), "party_member")
    assert _fields(member) == [
        ("member_kind", "string", False),
        ("member_ref", "string", False),
        ("party_id", "string", False),
        ("source_id", "string", True),
        ("name", "string", True),
        ("email", "string", True),
    ]
    assert list(field(member, "primary_key")) == ["member_kind", "member_ref"]


def test_ac_party_004_relationship():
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


def test_ac_party_004_party_batch_rows():
    build = _build()
    batch = _batch(build, "party_2")
    assert list(field(batch, "columns")) == ["party_id", "kind", "name", "email", "members"]
    assert list(field(batch, "types")) == ["string", "string", "string", "string", "bigint"]
    assert [list(r) for r in field(batch, "rows")] == [
        ["p3eeaae5fe1d7", "person", "Louise Kitchen", "louise.kitchen@enron.com", "2"],
        ["pb2a95d67a267", "organization", "Enron Corp.", None, "1"],
    ]


def test_ac_party_004_party_member_batch_rows():
    build = _build()
    batch = _batch(build, "party_member")
    assert list(field(batch, "columns")) == [
        "member_kind", "member_ref", "party_id", "source_id", "name", "email",
    ]
    assert list(field(batch, "types")) == ["string"] * 6
    assert [list(r) for r in field(batch, "rows")] == [
        ["participant", "louise.kitchen@enron.com", "p3eeaae5fe1d7", None,
         "Louise Kitchen", "louise.kitchen@enron.com"],
        ["table_row", "people:1", "p3eeaae5fe1d7", "sources/people.csv",
         "Kitchen, Louise", "louise.kitchen@enron.com"],
        ["table_row", "people:1:org", "pb2a95d67a267", "sources/people.csv",
         "Enron Corp.", None],
    ]


def test_ac_party_004_no_provenance_rows():
    build = _build()
    batches = list(field(build, "batches"))
    assert len(batches) == 2
    for batch in batches:
        assert list(field(batch, "provenance")) == []