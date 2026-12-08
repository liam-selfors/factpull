# hotdocs-criterion: sha256:d886c1f795ee036209cfa8b4a7838599a63483b6148559ac08977e57d4c006c2
"""AC-REC-002: a LogicalModel round-trips through to_dict / model_from_dict,
with its relationships rebuilt as Relationship instances."""

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_model():
    customer = fp_records.EntityType(
        name="customer",
        description="A customer.",
        primary_key=["customer_id"],
        fields=[
            fp_records.Field(
                name="customer_id",
                type="bigint",
                nullable=False,
                description="",
                accepted_values=None,
            ),
            fp_records.Field(
                name="email",
                type="string(320)",
                nullable=True,
                description="",
                accepted_values=None,
            ),
        ],
        source_ids=["sources/customers.csv"],
    )
    orders = fp_records.EntityType(
        name="orders",
        description="An order.",
        primary_key=["order_id"],
        fields=[
            fp_records.Field(
                name="order_id",
                type="bigint",
                nullable=False,
                description="",
                accepted_values=None,
            ),
            fp_records.Field(
                name="customer_id",
                type="bigint",
                nullable=False,
                description="",
                accepted_values=None,
            ),
        ],
        source_ids=["sources/orders.csv"],
    )
    relationship = fp_records.Relationship(
        name="orders_customer",
        from_entity="orders",
        from_fields=["customer_id"],
        to_entity="customer",
        to_fields=["customer_id"],
        nullable=False,
    )
    return fp_records.LogicalModel(
        entity_types=[customer, orders],
        relationships=[relationship],
    )


def test_ac_rec_002_logical_model_round_trip():
    m = build_model()
    expected = build_model()

    result = fp_records.model_from_dict(fp_records.to_dict(m))

    assert result == m
    assert result == expected

    relationships = field(result, "relationships")
    assert len(relationships) == 1
    assert isinstance(relationships[0], fp_records.Relationship)
    assert field(relationships[0], "name") == "orders_customer"
    assert field(relationships[0], "from_entity") == "orders"
    assert field(relationships[0], "from_fields") == ["customer_id"]
    assert field(relationships[0], "to_entity") == "customer"
    assert field(relationships[0], "to_fields") == ["customer_id"]
    assert field(relationships[0], "nullable") is False