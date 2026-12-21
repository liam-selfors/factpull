# hotdocs-criterion: sha256:5d5b308038e2061c1904f913330bef7af8ff7bce14a9a9f37404e27432c1a927
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def column_by_name(profile, name):
    for column in field(profile, "columns"):
        if field(column, "name") == name:
            return column
    raise AssertionError("no column named " + repr(name))


def make_profile():
    return table_profiler.profile_table(
        "Customers",
        "sources/Customers.csv",
        ["Customer ID", "Name", "Email", "name"],
        [
            ["1", "Ada", "ada@x.io", "a"],
            ["2", "Bob", None, "b"],
            ["3", "Ada", "c@x.io", "c"],
        ],
    )


def test_profile_table_name_row_count_and_primary_key():
    profile = make_profile()
    assert field(profile, "name") == "customers"
    assert field(profile, "row_count") == 3
    assert list(field(profile, "primary_key")) == ["customer_id"]


def test_profile_table_column_names_are_normalized_and_deduplicated():
    profile = make_profile()
    names = [field(column, "name") for column in field(profile, "columns")]
    assert names == ["customer_id", "name", "email", "name_2"]


def test_profile_table_email_column_statistics():
    profile = make_profile()
    email = column_by_name(profile, "email")
    assert field(email, "type") == "string(16)"
    assert field(email, "nullable") is True
    assert field(email, "null_count") == 1
    assert field(email, "distinct_count") == 2
    assert field(email, "max_length") == 8
    assert field(email, "unique") is False


def test_profile_table_name_column_not_unique():
    profile = make_profile()
    name = column_by_name(profile, "name")
    assert field(name, "distinct_count") == 2
    assert field(name, "unique") is False


def test_profile_table_customer_id_column():
    profile = make_profile()
    customer_id = column_by_name(profile, "customer_id")
    assert field(customer_id, "source_name") == "Customer ID"
    assert field(customer_id, "type") == "integer"
    assert field(customer_id, "unique") is True