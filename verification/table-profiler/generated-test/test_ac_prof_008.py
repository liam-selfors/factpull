# hotdocs-criterion: sha256:56176178f8bf811fa3bdb66ac5adfccdc805aafc767314b102bfa6d75f33d9f4
"""AC-PROF-008: profile_table names, statistics, unique flags and primary keys (R-PROF-003)."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_empty_table_with_digit_leading_name_and_blank_header():
    profile = table_profiler.profile_table(
        name="2024 Sales!",
        source_id="sources/sales.csv",
        columns=["", "Amount"],
        rows=[],
    )

    assert field(profile, "name") == "c_2024_sales"
    assert field(profile, "row_count") == 0
    assert list(field(profile, "primary_key")) == []

    columns = list(field(profile, "columns"))
    assert [field(c, "name") for c in columns] == ["column_1", "amount"]

    for column in columns:
        assert field(column, "type") == "string(16)"
        assert field(column, "nullable") is False
        assert field(column, "null_count") == 0
        assert field(column, "distinct_count") == 0
        assert field(column, "max_length") == 0
        assert field(column, "unique") is False


def test_name_without_alphanumerics_becomes_table_and_code_is_key():
    profile = table_profiler.profile_table(
        name="***",
        source_id="sources/codes.csv",
        columns=["code"],
        rows=[["A"], ["B"]],
    )

    assert field(profile, "name") == "table"
    assert list(field(profile, "primary_key")) == ["code"]


def test_singular_table_id_is_key_when_id_has_none():
    profile = table_profiler.profile_table(
        name="items",
        source_id="sources/items.csv",
        columns=["item_id", "id"],
        rows=[["1", None], ["2", "5"]],
    )

    assert list(field(profile, "primary_key")) == ["item_id"]