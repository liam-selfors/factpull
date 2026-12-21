# hotdocs-criterion: sha256:dfe5c577ec0a3d0964078a8ab22b57ded70a4c0d384ea49cf46d73689e553c74
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(profile, name):
    matches = [c for c in field(profile, "columns") if field(c, "name") == name]
    assert len(matches) == 1, "expected exactly one column named " + repr(name)
    return matches[0]


def test_ac_prof_003_profile_table_names_stats_and_key():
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

    email = _column(profile, "email")
    assert field(email, "type") == "string(16)"
    assert field(email, "nullable") is True
    assert field(email, "null_count") == 1
    assert field(email, "distinct_count") == 2
    assert field(email, "max_length") == 8
    assert field(email, "unique") is False

    name = _column(profile, "name")
    assert field(name, "distinct_count") == 2
    assert field(name, "unique") is False

    customer_id = _column(profile, "customer_id")
    assert field(customer_id, "source_name") == "Customer ID"
    assert field(customer_id, "type") == "integer"
    assert field(customer_id, "unique") is True