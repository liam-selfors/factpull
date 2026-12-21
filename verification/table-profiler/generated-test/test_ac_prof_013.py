# hotdocs-criterion: sha256:cec953c4b3d23358420f7c2b9228a6584143a295dc84ba1a1b272fa92d30dd7b
"""AC-PROF-013: name rule first, source only breaks ties between name matches (R-PROF-007)."""

import dataclasses

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def renamed(profile, new_name):
    if dataclasses.is_dataclass(profile) and not isinstance(profile, type):
        return dataclasses.replace(profile, name=new_name)
    if isinstance(profile, dict):
        copy = dict(profile)
        copy["name"] = new_name
        return copy
    setattr(profile, "name", new_name)
    return profile


def inclusions_from(inclusions, from_table, from_column):
    return [
        inc
        for inc in inclusions
        if field(inc, "from_table") == from_table
        and field(inc, "from_column") == from_column
    ]


def test_nested_tables_link_to_parent_in_same_file_when_full_names_repeat():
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
    a2 = renamed(a2, "orders_items_2")
    t2 = table_profiler.profile_table(
        "orders.items.tags",
        "b/orders.json",
        ["orders.items.tags_id", "orders.items_id", "value"],
        t2_rows,
    )
    t2 = renamed(t2, "orders_items_tags_2")

    assert field(a1, "name") == "orders_items"
    assert field(t1, "name") == "orders_items_tags"
    assert field(a2, "name") == "orders_items_2"
    assert field(t2, "name") == "orders_items_tags_2"

    rows_by_table = {
        field(a1, "name"): a1_rows,
        field(t1, "name"): t1_rows,
        field(a2, "name"): a2_rows,
        field(t2, "name"): t2_rows,
    }

    result = list(table_profiler.find_relationships([a1, t1, a2, t2], rows_by_table))

    first = inclusions_from(result, "orders_items_tags", "orders_items_id")
    assert len(first) == 1, result
    assert field(first[0], "to_table") == "orders_items"
    assert field(first[0], "to_column") == "orders_items_id"

    second = inclusions_from(result, "orders_items_tags_2", "orders_items_id")
    assert len(second) == 1, result
    assert field(second[0], "to_table") == "orders_items_2"
    assert field(second[0], "to_column") == "orders_items_id"


def test_column_named_after_table_in_other_file_still_links_to_it():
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

    assert field(c, "name") == "customers"
    assert field(o, "name") == "shop"
    assert field(i, "name") == "shop_items"

    rows_by_table = {
        field(c, "name"): c_rows,
        field(o, "name"): o_rows,
        field(i, "name"): i_rows,
    }

    result = list(table_profiler.find_relationships([c, o, i], rows_by_table))

    to_customers = inclusions_from(result, "shop", "customer_id")
    assert len(to_customers) == 1, result
    assert field(to_customers[0], "to_table") == "customers"
    assert field(to_customers[0], "to_column") == "customer_id"

    to_shop = inclusions_from(result, "shop_items", "shop_id")
    assert len(to_shop) == 1, result
    assert field(to_shop[0], "to_table") == "shop"
    assert field(to_shop[0], "to_column") == "shop_id"