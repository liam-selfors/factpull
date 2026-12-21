# hotdocs-criterion: sha256:28dabd737c622b610be70da7a4eb483409ab9e1bd41aff17d6d5f4c58a3dd631
"""AC-PROF-008: profile_table names, statistics and primary keys (R-PROF-003)."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_empty_table_with_unnamed_column_and_digit_leading_name():
    profile = table_profiler.profile_table(
        "2024 Sales!", "sources/sales.csv", ["", "Amount"], []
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


def test_name_with_no_usable_characters_becomes_table_and_code_is_key():
    profile = table_profiler.profile_table(
        "***", "sources/codes.csv", ["code"], [["A"], ["B"]]
    )
    assert field(profile, "name") == "table"
    assert list(field(profile, "primary_key")) == ["code"]


def test_id_column_with_none_is_not_key_candidate():
    profile = table_profiler.profile_table(
        "items",
        "sources/items.csv",
        ["item_id", "id"],
        [["1", None], ["2", "5"]],
    )
    assert list(field(profile, "primary_key")) == ["item_id"]