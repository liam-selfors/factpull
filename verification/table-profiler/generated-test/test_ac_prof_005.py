# hotdocs-criterion: sha256:605e32e04e1dcee2a3e0083e3ffb7d024f089064c46a1c2aaafad88515d54082
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_tuple(inclusion):
    return (
        field(inclusion, "from_table"),
        field(inclusion, "from_column"),
        field(inclusion, "to_table"),
        field(inclusion, "to_column"),
    )


def test_ac_prof_005_find_relationships_prefers_named_target():
    customers_rows = [["1", "Ada"], ["2", "Bob"]]
    orders_rows = [["10", "1", "5"], ["11", "2", "7"], ["12", "1", "1"]]
    products_rows = [["1"], ["2"], ["5"]]

    customers = table_profiler.profile_table(
        "customers", "sources/customers.csv", ["customer_id", "name"], customers_rows
    )
    orders = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        ["order_id", "customer_id", "total"],
        orders_rows,
    )
    products = table_profiler.profile_table(
        "products", "sources/products.csv", ["product_id"], products_rows
    )

    profiles = [customers, orders, products]
    rows_by_table = {
        "customers": customers_rows,
        "orders": orders_rows,
        "products": products_rows,
    }

    result = table_profiler.find_relationships(profiles, rows_by_table)

    result = list(result)
    assert len(result) == 1
    assert [as_tuple(r) for r in result] == [
        ("orders", "customer_id", "customers", "customer_id")
    ]

    expected = table_profiler.Inclusion(
        from_table="orders",
        from_column="customer_id",
        to_table="customers",
        to_column="customer_id",
    )
    assert result == [expected]