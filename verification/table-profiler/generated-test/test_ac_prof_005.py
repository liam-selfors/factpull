# hotdocs-criterion: sha256:ef3a3fe4d4a1b09dc19ad60d3383dcd26c6b906527b1b9866f5d56db342cb11d
"""AC-PROF-005: find_relationships returns exactly the one inclusion the
Relationships rules select, sorted by (from_table, from_column).

Covers: R-PROF-004
"""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CUSTOMERS_COLUMNS = ["customer_id", "name"]
CUSTOMERS_ROWS = [["1", "Ada"], ["2", "Bob"]]

ORDERS_COLUMNS = ["order_id", "customer_id", "total"]
ORDERS_ROWS = [["10", "1", "5"], ["11", "2", "7"], ["12", "1", "1"]]

PRODUCTS_COLUMNS = ["product_id"]
PRODUCTS_ROWS = [["1"], ["2"], ["5"]]


def _profiles():
    customers = table_profiler.profile_table(
        "customers",
        "sources/customers.csv",
        list(CUSTOMERS_COLUMNS),
        [list(r) for r in CUSTOMERS_ROWS],
    )
    orders = table_profiler.profile_table(
        "orders",
        "sources/orders.csv",
        list(ORDERS_COLUMNS),
        [list(r) for r in ORDERS_ROWS],
    )
    products = table_profiler.profile_table(
        "products",
        "sources/products.csv",
        list(PRODUCTS_COLUMNS),
        [list(r) for r in PRODUCTS_ROWS],
    )
    return [customers, orders, products]


def _rows_by_table():
    return {
        "customers": [list(r) for r in CUSTOMERS_ROWS],
        "orders": [list(r) for r in ORDERS_ROWS],
        "products": [list(r) for r in PRODUCTS_ROWS],
    }


def _as_tuple(inclusion):
    return (
        field(inclusion, "from_table"),
        field(inclusion, "from_column"),
        field(inclusion, "to_table"),
        field(inclusion, "to_column"),
    )


def test_find_relationships_returns_exactly_orders_customer_id_inclusion():
    profiles = _profiles()
    result = table_profiler.find_relationships(profiles, _rows_by_table())

    result = list(result)
    assert [_as_tuple(inc) for inc in result] == [
        ("orders", "customer_id", "customers", "customer_id"),
    ]


def test_find_relationships_result_equals_inclusion_dataclass():
    profiles = _profiles()
    result = list(table_profiler.find_relationships(profiles, _rows_by_table()))

    expected = table_profiler.Inclusion(
        from_table="orders",
        from_column="customer_id",
        to_table="customers",
        to_column="customer_id",
    )
    assert result == [expected]


def test_orders_total_is_not_linked_to_products():
    profiles = _profiles()
    result = list(table_profiler.find_relationships(profiles, _rows_by_table()))

    from_pairs = [
        (field(inc, "from_table"), field(inc, "from_column")) for inc in result
    ]
    assert ("orders", "total") not in from_pairs
    assert all(field(inc, "to_table") != "products" for inc in result)