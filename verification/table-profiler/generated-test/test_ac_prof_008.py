# hotdocs-criterion: sha256:330f17874766c491f00af2bc2cc37bfcbd28d685812666e0a6b36a653ccf7856
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_empty_rows_normalized_names_and_string16_columns():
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


def test_empty_table_name_becomes_table_and_code_is_primary_key():
    profile = table_profiler.profile_table(
        "***", "sources/codes.csv", ["code"], [["A"], ["B"]]
    )
    assert field(profile, "name") == "table"
    assert list(field(profile, "primary_key")) == ["code"]


def test_id_with_none_is_not_candidate_and_singular_table_id_wins():
    profile = table_profiler.profile_table(
        "items",
        "sources/items.csv",
        ["item_id", "id"],
        [["1", None], ["2", "5"]],
    )
    assert list(field(profile, "primary_key")) == ["item_id"]