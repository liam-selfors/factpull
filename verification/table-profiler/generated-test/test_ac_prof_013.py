# hotdocs-criterion: sha256:3bcb48e649fecb47d3f82ab40c3868d5d86499b03195160fc924800f0599a3fb
import dataclasses

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def rename(profile, new_name):
    try:
        setattr(profile, "name", new_name)
        return profile
    except (dataclasses.FrozenInstanceError, AttributeError, TypeError):
        return dataclasses.replace(profile, name=new_name)


def targets(inclusions, from_table, from_column):
    return [
        field(inc, "to_table")
        for inc in inclusions
        if field(inc, "from_table") == from_table
        and field(inc, "from_column") == from_column
    ]


def test_nested_table_links_to_parent_in_same_file():
    a1_rows = [["1", "x"], ["2", "y"]]
    a1 = table_profiler.profile_table(
        "orders.items", "a/orders.json", ["orders.items_id", "sku"], a1_rows
    )
    t1_rows = [["1", "1", "p"], ["2", "2", "q"]]
    t1 = table_profiler.profile_table(
        "orders.items.tags",
        "a/orders.json",
        ["orders.items.tags_id", "orders.items_id", "value"],
        t1_rows,
    )
    a2_rows = [["1", "z"], ["2", "w"]]
    a2 = table_profiler.profile_table(
        "orders.items", "b/orders.json", ["orders.items_id", "sku"], a2_rows
    )
    a2 = rename(a2, "orders_items_2")
    t2_rows = [["1", "2", "r"]]
    t2 = table_profiler.profile_table(
        "orders.items.tags",
        "b/orders.json",
        ["orders.items.tags_id", "orders.items_id", "value"],
        t2_rows,
    )
    t2 = rename(t2, "orders_items_tags_2")

    rows_by_table = {
        field(a1, "name"): a1_rows,
        field(t1, "name"): t1_rows,
        field(a2, "name"): a2_rows,
        field(t2, "name"): t2_rows,
    }
    assert set(rows_by_table) == {
        "orders_items",
        "orders_items_tags",
        "orders_items_2",
        "orders_items_tags_2",
    }

    result = table_profiler.find_relationships([a1, t1, a2, t2], rows_by_table)

    assert targets(result, "orders_items_tags", "orders_items_id") == ["orders_items"]
    assert targets(result, "orders_items_tags_2", "orders_items_id") == ["orders_items_2"]


def test_name_match_in_other_file_wins_over_same_file():
    c_rows = [["1", "Ada"], ["2", "Bo"]]
    c = table_profiler.profile_table(
        "customers", "customers.csv", ["customer_id", "name"], c_rows
    )
    o_rows = [["1", "1"], ["2", "2"], ["3", "1"]]
    o = table_profiler.profile_table(
        "shop", "shop.json", ["shop_id", "customer_id"], o_rows
    )
    i_rows = [["1", "1", "x"], ["2", "2", "y"]]
    i = table_profiler.profile_table(
        "shop.items", "shop.json", ["shop.items_id", "shop_id", "sku"], i_rows
    )

    rows_by_table = {
        field(c, "name"): c_rows,
        field(o, "name"): o_rows,
        field(i, "name"): i_rows,
    }
    assert set(rows_by_table) == {"customers", "shop", "shop_items"}

    result = table_profiler.find_relationships([c, o, i], rows_by_table)

    assert targets(result, "shop", "customer_id") == ["customers"]
    assert targets(result, "shop_items", "shop_id") == ["shop"]