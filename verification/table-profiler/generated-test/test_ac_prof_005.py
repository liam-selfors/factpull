# hotdocs-criterion: sha256:04ebca18638bc04521dc38e06b0c0d42457c1fd788073cad3aa7c7fe9bd683e2
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_find_relationships_returns_only_orders_customer_id_inclusion():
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
    assert result == [expected]