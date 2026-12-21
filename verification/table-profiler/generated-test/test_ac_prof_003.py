# hotdocs-criterion: sha256:eeefdbadf2163c830385a926cafe7d6787bd94ea48936a7513c101ffc6177449
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(profile, name):
    matches = [c for c in field(profile, "columns") if field(c, "name") == name]
    assert len(matches) == 1, "expected exactly one column named " + repr(name)
    return matches[0]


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


def test_ac_prof_003_table_level_fields():
    profile = _profile()
    assert field(profile, "name") == "customers"
    assert field(profile, "row_count") == 3
    assert list(field(profile, "primary_key")) == ["customer_id"]
    names = [field(c, "name") for c in field(profile, "columns")]
    assert names == ["customer_id", "name", "email", "name_2"]


def test_ac_prof_003_email_column():
    email = _column(_profile(), "email")
    assert field(email, "type") == "string(16)"
    assert field(email, "nullable") is True
    assert field(email, "null_count") == 1
    assert field(email, "distinct_count") == 2
    assert field(email, "max_length") == 8
    assert field(email, "unique") is False


def test_ac_prof_003_name_column():
    name = _column(_profile(), "name")
    assert field(name, "distinct_count") == 2
    assert field(name, "unique") is False


def test_ac_prof_003_customer_id_column():
    cid = _column(_profile(), "customer_id")
    assert field(cid, "source_name") == "Customer ID"
    assert field(cid, "type") == "integer"
    assert field(cid, "unique") is True