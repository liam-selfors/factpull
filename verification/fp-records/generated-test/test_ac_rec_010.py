# hotdocs-criterion: sha256:8eb7a8d23b9b5dfe355a8bc156f96772c2e3a9241b7f66736b4013775e99fe19
"""AC-REC-010: dataclasses built with only required fields get the documented defaults."""

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_source_defaults():
    s = fp_records.Source(source_id="s", kind="text", content_hash="0" * 64)
    assert field(s, "path") is None
    assert field(s, "media_type") is None
    assert field(s, "meta") == {}
    assert isinstance(field(s, "meta"), dict)


def test_source_meta_not_shared():
    a = fp_records.Source(source_id="s", kind="text", content_hash="0" * 64)
    b = fp_records.Source(source_id="s", kind="text", content_hash="0" * 64)
    a.meta["k"] = "v"
    assert b.meta == {}


def test_entity_type_source_ids_not_shared():
    x = fp_records.EntityType(name="a")
    y = fp_records.EntityType(name="a")
    x.source_ids.append("f")
    assert field(y, "source_ids") == []
    assert field(x, "source_ids") == ["f"]


def test_entity_type_list_defaults():
    x = fp_records.EntityType(name="a")
    assert field(x, "description") is None
    assert field(x, "primary_key") == []
    assert field(x, "fields") == []
    assert field(x, "source_ids") == []


def test_field_defaults():
    f = fp_records.Field(name="id", type="bigint")
    assert field(f, "nullable") is True
    assert field(f, "description") is None
    assert field(f, "accepted_values") is None


def test_evidence_defaults():
    e = fp_records.Evidence(source_id="s", location=fp_records.Location(), quote="q")
    assert field(e, "confidence") == 1.0
    loc = field(e, "location")
    for name in ("row", "column", "pointer", "start", "end", "page"):
        assert field(loc, name) is None, name


def test_logical_model_defaults():
    m = fp_records.LogicalModel()
    assert field(m, "entity_types") == []
    assert field(m, "relationships") == []


def test_logical_model_lists_not_shared():
    a = fp_records.LogicalModel()
    b = fp_records.LogicalModel()
    a.entity_types.append(fp_records.EntityType(name="x"))
    a.relationships.append(
        fp_records.Relationship(
            name="r", from_entity="x", from_fields=["id"], to_entity="y", to_fields=["id"]
        )
    )
    assert field(b, "entity_types") == []
    assert field(b, "relationships") == []