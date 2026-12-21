# hotdocs-criterion: sha256:2039664fa4a510c5e42fa97ccbea6660e5854fc90c483950102a30db0e6781f1
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _profile():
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


def _column(profile, name):
    matches = [c for c in field(profile, "columns") if field(c, "name") == name]
    assert len(matches) == 1, "expected exactly one column named " + repr(name)
    return matches[0]


def test_ac_prof_003_profile_table_name_row_count_and_primary_key():
    profile = _profile()
    assert field(profile, "name") == "customers"
    assert field(profile, "row_count") == 3
    assert list(field(profile, "primary_key")) == ["customer_id"]


def test_ac_prof_003_column_names_deduplicated_in_order():
    profile = _profile()
    names = [field(c, "name") for c in field(profile, "columns")]
    assert names == ["customer_id", "name", "email", "name_2"]


def test_ac_prof_003_email_column_statistics():
    profile = _profile()
    email = _column(profile, "email")
    assert field(email, "type") == "string(16)"
    assert field(email, "nullable") is True
    assert field(email, "null_count") == 1
    assert field(email, "distinct_count") == 2
    assert field(email, "max_length") == 8
    assert field(email, "unique") is False


def test_ac_prof_003_name_column_statistics():
    profile = _profile()
    name = _column(profile, "name")
    assert field(name, "distinct_count") == 2
    assert field(name, "unique") is False


def test_ac_prof_003_customer_id_column():
    profile = _profile()
    cid = _column(profile, "customer_id")
    assert field(cid, "source_name") == "Customer ID"
    assert field(cid, "type") == "integer"
    assert field(cid, "unique") is True