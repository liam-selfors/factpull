# hotdocs-criterion: sha256:9ddba9c1bd52e327d1e52a41a1351851ed83d9459ca5bfca807ab66e83d98d42
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def column_by_name(profile, name):
    matches = [c for c in field(profile, "columns") if field(c, "name") == name]
    assert len(matches) == 1, "expected exactly one column named " + repr(name)
    return matches[0]


def test_ac_prof_003_profile_table_profiles_and_keys():
    profile = table_profiler.profile_table(
        "Customers",
        "sources/Customers.csv",
        ["Customer ID", "Name", "Email", "name"],
        [
            ["1", "Ada", "ada@x.io", "a"],
            ["2", "Bob", None, "b"],
            ["3", "Ada", "c@x.io", "c"],
        ],
    )

    assert field(profile, "name") == "customers"
    assert field(profile, "row_count") == 3
    assert list(field(profile, "primary_key")) == ["customer_id"]

    column_names = [field(c, "name") for c in field(profile, "columns")]
    assert column_names == ["customer_id", "name", "email", "name_2"]

    email = column_by_name(profile, "email")
    assert field(email, "type") == "string(16)"
    assert field(email, "nullable") is True
    assert field(email, "null_count") == 1
    assert field(email, "distinct_count") == 2
    assert field(email, "max_length") == 8
    assert field(email, "unique") is False

    name = column_by_name(profile, "name")
    assert field(name, "distinct_count") == 2
    assert field(name, "unique") is False

    customer_id = column_by_name(profile, "customer_id")
    assert field(customer_id, "source_name") == "Customer ID"
    assert field(customer_id, "type") == "integer"
    assert field(customer_id, "unique") is True