# hotdocs-criterion: sha256:7ffc8f4f45a5cc050c7e4d28c4ce1e2b3162be52ca475879099fa34e549e128e
"""AC-PROF-013: the name rule comes first; a column's own source only breaks
ties between several name matches (R-PROF-007)."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def set_name(profile, new_name):
    if isinstance(profile, dict):
        profile["name"] = new_name
    else:
        setattr(profile, "name", new_name)
    return profile


def targets_of(inclusions, from_table, from_column):
    return [
        (field(inc, "to_table"), field(inc, "to_column"))
        for inc in inclusions
        if field(inc, "from_table") == from_table
        and field(inc, "from_column") == from_column
    ]


def test_nested_table_links_to_parent_in_same_file():
    a1_rows = [["1", "x"], ["2", "y"]]
    t1_rows = [["1", "1", "p"], ["2", "2", "q"]]
    a2_rows = [["1", "z"], ["2", "w"]]
    t2_rows = [["1", "2", "r"]]

    a1 = table_profiler.profile_table(
        "orders.items", "a/orders.json", ["orders.items_id", "sku"], a1_rows
    )
    t1 = table_profiler.profile_table(
        "orders.items.tags",
        "a/orders.json",
        ["orders.items.tags_id", "orders.items_id", "value"],
        t1_rows,
    )
    a2 = table_profiler.profile_table(
        "orders.items", "b/orders.json", ["orders.items_id", "sku"], a2_rows
    )
    set_name(a2, "orders_items_2")
    t2 = table_profiler.profile_table(
        "orders.items.tags",
        "b/orders.json",
        ["orders.items.tags_id", "orders.items_id", "value"],
        t2_rows,
    )
    set_name(t2, "orders_items_tags_2")

    rows_by_table = {
        field(a1, "name"): a1_rows,
        field(t1, "name"): t1_rows,
        field(a2, "name"): a2_rows,
        field(t2, "name"): t2_rows,
    }
    assert field(t1, "name") == "orders_items_tags"
    assert field(a1, "name") == "orders_items"

    inclusions = table_profiler.find_relationships([a1, t1, a2, t2], rows_by_table)

    first = targets_of(inclusions, "orders_items_tags", "orders_items_id")
    assert [t for t, _ in first] == ["orders_items"], first

    second = targets_of(inclusions, "orders_items_tags_2", "orders_items_id")
    assert [t for t, _ in second] == ["orders_items_2"], second


def test_column_named_after_table_in_other_file_still_links():
    c_rows = [["1", "Ada"], ["2", "Bo"]]
    o_rows = [["1", "1"], ["2", "2"], ["3", "1"]]
    i_rows = [["1", "1", "x"], ["2", "2", "y"]]

    c = table_profiler.profile_table(
        "customers", "customers.csv", ["customer_id", "name"], c_rows
    )
    o = table_profiler.profile_table(
        "shop", "shop.json", ["shop_id", "customer_id"], o_rows
    )
    i = table_profiler.profile_table(
        "shop.items", "shop.json", ["shop.items_id", "shop_id", "sku"], i_rows
    )

    rows_by_table = {
        field(c, "name"): c_rows,
        field(o, "name"): o_rows,
        field(i, "name"): i_rows,
    }
    assert field(i, "name") == "shop_items"

    inclusions = table_profiler.find_relationships([c, o, i], rows_by_table)

    shop_customer = targets_of(inclusions, "shop", "customer_id")
    assert [t for t, _ in shop_customer] == ["customers"], shop_customer

    items_shop = targets_of(inclusions, "shop_items", "shop_id")
    assert [t for t, _ in items_shop] == ["shop"], items_shop