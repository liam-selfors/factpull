# hotdocs-criterion: sha256:ab0010fff6c3fcb1d5946b81cfee2ddb3b4b2135704cb24858aed7c4303e5597
"""AC-REC-010: dataclass defaults when built with only required fields (R-REC-005)."""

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
    field(a, "meta")["k"] = "v"
    assert field(b, "meta") == {}


def test_entity_type_source_ids_not_shared():
    x = fp_records.EntityType(name="a")
    y = fp_records.EntityType(name="a")
    field(x, "source_ids").append("f")
    assert field(x, "source_ids") == ["f"]
    assert field(y, "source_ids") == []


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
    assert isinstance(field(m, "entity_types"), list)
    assert isinstance(field(m, "relationships"), list)