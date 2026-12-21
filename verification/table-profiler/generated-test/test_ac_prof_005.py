# hotdocs-criterion: sha256:cbb42c9b3125050a1f60d0bcec56d5122d532ec34eb7ab6b0ad34b55ee7daa97
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_prof_005_find_relationships_returns_exact_inclusions():
    customers_rows = [["1", "Ada"], ["2", "Bob"]]
    orders_rows = [["10", "1", "5"], ["11", "2", "7"], ["12", "1", "1"]]
    products_rows = [["1"], ["2"], ["5"]]

    profiles = [
        table_profiler.profile_table(
            "customers",
            "sources/customers.csv",
            ["customer_id", "name"],
            [list(r) for r in customers_rows],
        ),
        table_profiler.profile_table(
            "orders",
            "sources/orders.csv",
            ["order_id", "customer_id", "total"],
            [list(r) for r in orders_rows],
        ),
        table_profiler.profile_table(
            "products",
            "sources/products.csv",
            ["product_id"],
            [list(r) for r in products_rows],
        ),
    ]

    rows_by_table = {
        "customers": [list(r) for r in customers_rows],
        "orders": [list(r) for r in orders_rows],
        "products": [list(r) for r in products_rows],
    }

    result = table_profiler.find_relationships(profiles, rows_by_table)

    assert isinstance(result, list)
    observed = [
        (
            field(inc, "from_table"),
            field(inc, "from_column"),
            field(inc, "to_table"),
            field(inc, "to_column"),
        )
        for inc in result
    ]
    assert observed == [("orders", "customer_id", "customers", "customer_id")]

    expected = table_profiler.Inclusion(
        from_table="orders",
        from_column="customer_id",
        to_table="customers",
        to_column="customer_id",
    )
    assert result == [expected]