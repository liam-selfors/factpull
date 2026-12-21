# hotdocs-criterion: sha256:23424fc535549447c8350505ceb667e9bd360730751a8159b5e88e8fe3dbd457
"""AC-PROF-005: find_relationships returns exactly the orders.customer_id -> customers.customer_id inclusion."""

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


def test_find_relationships_returns_only_orders_customer_id_inclusion():
    customers_rows = [["1", "Ada"], ["2", "Bob"]]
    orders_rows = [["10", "1", "5"], ["11", "2", "7"], ["12", "1", "1"]]
    products_rows = [["1"], ["2"], ["5"]]

    customers = table_profiler.profile_table(
        "customers", "sources/customers.csv", ["customer_id", "name"], customers_rows
    )
    orders = table_profiler.profile_table(
        "orders", "sources/orders.csv", ["order_id", "customer_id", "total"], orders_rows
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

    result_list = list(result)
    assert [as_tuple(inc) for inc in result_list] == [
        ("orders", "customer_id", "customers", "customer_id")
    ]

    expected = table_profiler.Inclusion(
        from_table="orders",
        from_column="customer_id",
        to_table="customers",
        to_column="customer_id",
    )
    assert result_list == [expected]