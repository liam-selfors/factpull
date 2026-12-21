# hotdocs-criterion: sha256:4871a67de8e55fce319dd2532b723252ac31a0f7dc533350646720399592de8d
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


def test_ac_prof_005_find_relationships_returns_only_orders_customer_id():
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
    assert len(result) == 1, result
    assert [as_tuple(r) for r in result] == [
        ("orders", "customer_id", "customers", "customer_id")
    ]

    expected = table_profiler.Inclusion(
        from_table="orders",
        from_column="customer_id",
        to_table="customers",
        to_column="customer_id",
    )
    if not isinstance(result[0], dict):
        assert result == [expected]