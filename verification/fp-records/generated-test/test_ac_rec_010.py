# hotdocs-criterion: sha256:5895e04ee7ecc86900f421a5b8f4333d4db09dd87218351949f05ee5c211edc3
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


def test_entity_type_other_lists_not_shared():
    x = fp_records.EntityType(name="a")
    y = fp_records.EntityType(name="a")
    field(x, "primary_key").append("id")
    field(x, "fields").append(fp_records.Field(name="id", type="bigint"))
    assert field(y, "primary_key") == []
    assert field(y, "fields") == []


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
    field(a, "entity_types").append(fp_records.EntityType(name="a"))
    field(a, "relationships").append("r")
    assert field(b, "entity_types") == []
    assert field(b, "relationships") == []