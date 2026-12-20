# hotdocs-criterion: sha256:3352aaff3d25846edf257894efbab17756b03f7d3e0d14addf1833d0f42d3d51
"""AC-REC-002: model_from_dict(to_dict(m)) equals m and rebuilds relationships as Relationship."""

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_model():
    customer = fp_records.EntityType(
        name="customer",
        primary_key=["customer_id"],
        fields=[
            fp_records.Field(name="customer_id", type="bigint", nullable=False),
            fp_records.Field(name="email", type="string(320)"),
        ],
    )
    orders = fp_records.EntityType(
        name="orders",
        fields=[
            fp_records.Field(name="customer_id", type="bigint", nullable=False),
        ],
    )
    rel = fp_records.Relationship(
        name="orders_customer",
        from_entity="orders",
        from_fields=["customer_id"],
        to_entity="customer",
        to_fields=["customer_id"],
    )
    return fp_records.LogicalModel(
        entity_types=[customer, orders],
        relationships=[rel],
    )


def test_ac_rec_002_logical_model_round_trip():
    m = build_model()

    result = fp_records.model_from_dict(fp_records.to_dict(m))

    assert result == m
    assert isinstance(result, fp_records.LogicalModel)

    relationships = field(result, "relationships")
    assert len(relationships) == 1
    rel = relationships[0]
    assert isinstance(rel, fp_records.Relationship)
    assert field(rel, "name") == "orders_customer"
    assert field(rel, "from_entity") == "orders"
    assert field(rel, "from_fields") == ["customer_id"]
    assert field(rel, "to_entity") == "customer"
    assert field(rel, "to_fields") == ["customer_id"]

    entity_types = field(result, "entity_types")
    assert all(isinstance(et, fp_records.EntityType) for et in entity_types)
    customer = entity_types[0]
    assert field(customer, "primary_key") == ["customer_id"]
    customer_fields = field(customer, "fields")
    assert all(isinstance(f, fp_records.Field) for f in customer_fields)
    assert field(customer_fields[0], "nullable") is False
    assert field(customer_fields[1], "type") == "string(320)"