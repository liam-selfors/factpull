# hotdocs-criterion: sha256:95ca19564c2260fdb843ae90455e4541cefdc083eaeb72e8fa367deb849f7500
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


def test_ac_prof_009_relationships_respect_type_compatibility():
    tables = [
        ("codes", ["code"], [["1"], ["2"], ["x"]]),
        ("users", ["user_id"], [["1"], ["2"]]),
        ("logins", ["login_id", "user_id", "code"], [["7", "1", "1"], ["8", "2", "x"]]),
        ("empty", ["empty_id", "user_id"], []),
    ]

    profiles = []
    rows_by_table = {}
    for name, columns, rows in tables:
        profile = table_profiler.profile_table(
            name, "sources/" + name + ".csv", list(columns), [list(r) for r in rows]
        )
        profiles.append(profile)
        rows_by_table[field(profile, "name")] = [list(r) for r in rows]

    # Sanity: the table names normalize to themselves.
    assert sorted(rows_by_table) == ["codes", "empty", "logins", "users"]

    result = table_profiler.find_relationships(profiles, rows_by_table)
    result = list(result)

    expected = [
        ("logins", "code", "codes", "code"),
        ("logins", "user_id", "users", "user_id"),
    ]
    assert [as_tuple(r) for r in result] == expected

    expected_objects = [
        table_profiler.Inclusion(
            from_table="logins", from_column="code", to_table="codes", to_column="code"
        ),
        table_profiler.Inclusion(
            from_table="logins", from_column="user_id", to_table="users", to_column="user_id"
        ),
    ]
    if not any(isinstance(r, dict) for r in result):
        assert result == expected_objects