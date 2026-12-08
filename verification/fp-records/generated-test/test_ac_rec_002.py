# hotdocs-criterion: sha256:e399f97c26ccf91b0665dde85f3dcb1e205bbd2b084d08367f4dd48e6d304998
import json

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
    rel = fp_records.Relationship(
        name="orders_customer",
        from_entity="orders",
        from_fields=["customer_id"],
        to_entity="customer",
        to_fields=["customer_id"],
        nullable=False,
    )
    return fp_records.LogicalModel(
        entity_types=[customer, orders],
        relationships=[rel],
    )


def test_ac_rec_002_logical_model_round_trip():
    m = build_model()

    d = fp_records.to_dict(m)
    assert isinstance(d, dict)
    # Plain JSON types: survives a JSON round trip unchanged.
    assert json.loads(json.dumps(d)) == d

    result = fp_records.model_from_dict(d)

    assert result == m
    relationships = field(result, "relationships")
    assert len(relationships) == 1
    assert isinstance(relationships[0], fp_records.Relationship)
    assert field(relationships[0], "name") == "orders_customer"
    assert field(relationships[0], "from_entity") == "orders"
    assert field(relationships[0], "from_fields") == ["customer_id"]
    assert field(relationships[0], "to_entity") == "customer"
    assert field(relationships[0], "to_fields") == ["customer_id"]