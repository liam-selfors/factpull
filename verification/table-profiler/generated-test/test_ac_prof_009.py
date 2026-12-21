# hotdocs-criterion: sha256:dd24a181f58451d99a435c38966da008c4c5d6458ee7bc731fe22f2f11bec903
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_tuple(inclusion):
    return (
        field(inclusion, "from_table"),
        field(inclusion, "from_column"),
        field(inclusion, "to_table"),
        field(inclusion, "to_column"),
    )


def test_ac_prof_009_find_relationships_respects_types_and_empty_columns():
    tables = {
        "codes": (["code"], [["1"], ["2"], ["x"]]),
        "users": (["user_id"], [["1"], ["2"]]),
        "logins": (["login_id", "user_id", "code"], [["7", "1", "1"], ["8", "2", "x"]]),
        "empty": (["empty_id", "user_id"], []),
    }

    profiles = []
    rows_by_table = {}
    for name, (columns, rows) in tables.items():
        profile = table_profiler.profile_table(
            name, "sources/" + name + ".csv", columns, [list(r) for r in rows]
        )
        profiles.append(profile)
        rows_by_table[field(profile, "name")] = [list(r) for r in rows]

    result = table_profiler.find_relationships(profiles, rows_by_table)

    assert isinstance(result, list)
    actual = [as_tuple(inclusion) for inclusion in result]
    expected = [
        ("logins", "code", "codes", "code"),
        ("logins", "user_id", "users", "user_id"),
    ]
    assert actual == expected

    expected_objects = [
        table_profiler.Inclusion(
            from_table="logins", from_column="code", to_table="codes", to_column="code"
        ),
        table_profiler.Inclusion(
            from_table="logins", from_column="user_id", to_table="users", to_column="user_id"
        ),
    ]
    assert result == expected_objects