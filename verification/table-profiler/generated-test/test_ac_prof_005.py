# hotdocs-criterion: sha256:9368fdde56e087b00aa308c7cda9d439140b97f491bc0939b9903811cc72b8ff
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_prof_005_find_relationships_returns_exactly_orders_customer_id_to_customers():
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

    assert isinstance(result, list)
    actual = [
        (
            field(inc, "from_table"),
            field(inc, "from_column"),
            field(inc, "to_table"),
            field(inc, "to_column"),
        )
        for inc in result
    ]
    assert actual == [("orders", "customer_id", "customers", "customer_id")]

    expected = table_profiler.Inclusion(
        from_table="orders",
        from_column="customer_id",
        to_table="customers",
        to_column="customer_id",
    )
    assert len(result) == 1
    if not isinstance(result[0], dict):
        assert result[0] == expected