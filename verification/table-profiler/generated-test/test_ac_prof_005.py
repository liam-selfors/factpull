# hotdocs-criterion: sha256:8669ed845b77361098b74097387cb404143a652554e88eb0978fecd833005e50
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CUSTOMERS_COLUMNS = ["customer_id", "name"]
CUSTOMERS_ROWS = [["1", "Ada"], ["2", "Bob"]]

ORDERS_COLUMNS = ["order_id", "customer_id", "total"]
ORDERS_ROWS = [["10", "1", "5"], ["11", "2", "7"], ["12", "1", "1"]]

PRODUCTS_COLUMNS = ["product_id"]
PRODUCTS_ROWS = [["1"], ["2"], ["5"]]


def _build():
    profiles = [
        table_profiler.profile_table(
            "customers",
            "sources/customers.csv",
            list(CUSTOMERS_COLUMNS),
            [list(r) for r in CUSTOMERS_ROWS],
        ),
        table_profiler.profile_table(
            "orders",
            "sources/orders.csv",
            list(ORDERS_COLUMNS),
            [list(r) for r in ORDERS_ROWS],
        ),
        table_profiler.profile_table(
            "products",
            "sources/products.csv",
            list(PRODUCTS_COLUMNS),
            [list(r) for r in PRODUCTS_ROWS],
        ),
    ]
    rows_by_table = {
        "customers": [list(r) for r in CUSTOMERS_ROWS],
        "orders": [list(r) for r in ORDERS_ROWS],
        "products": [list(r) for r in PRODUCTS_ROWS],
    }
    return profiles, rows_by_table


def _as_tuple(inclusion):
    return (
        field(inclusion, "from_table"),
        field(inclusion, "from_column"),
        field(inclusion, "to_table"),
        field(inclusion, "to_column"),
    )


def test_ac_prof_005_find_relationships_returns_exactly_orders_customer_id():
    profiles, rows_by_table = _build()

    result = table_profiler.find_relationships(profiles, rows_by_table)

    result = list(result)
    assert len(result) == 1, [_as_tuple(r) for r in result]
    assert _as_tuple(result[0]) == (
        "orders",
        "customer_id",
        "customers",
        "customer_id",
    )


def test_ac_prof_005_equals_inclusion_dataclass():
    profiles, rows_by_table = _build()

    result = table_profiler.find_relationships(profiles, rows_by_table)

    expected = table_profiler.Inclusion(
        from_table="orders",
        from_column="customer_id",
        to_table="customers",
        to_column="customer_id",
    )
    assert list(result) == [expected]


def test_ac_prof_005_orders_total_not_linked():
    profiles, rows_by_table = _build()

    result = table_profiler.find_relationships(profiles, rows_by_table)

    for inclusion in result:
        assert not (
            field(inclusion, "from_table") == "orders"
            and field(inclusion, "from_column") == "total"
        ), _as_tuple(inclusion)