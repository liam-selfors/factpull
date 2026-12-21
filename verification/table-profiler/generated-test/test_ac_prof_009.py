# hotdocs-criterion: sha256:1900cb4d6c8cc200f793546a540a33a1588ee910c1f2ac67ce5dfb2714971f5d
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


def test_ac_prof_009_type_compatibility_and_empty_tables():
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
            name,
            "sources/" + name + ".csv",
            list(columns),
            [list(row) for row in rows],
        )
        profiles.append(profile)
        rows_by_table[field(profile, "name")] = [list(row) for row in rows]

    result = table_profiler.find_relationships(profiles, rows_by_table)
    result = list(result)

    assert [as_tuple(r) for r in result] == [
        ("logins", "code", "codes", "code"),
        ("logins", "user_id", "users", "user_id"),
    ]

    expected = [
        table_profiler.Inclusion(
            from_table="logins", from_column="code", to_table="codes", to_column="code"
        ),
        table_profiler.Inclusion(
            from_table="logins", from_column="user_id", to_table="users", to_column="user_id"
        ),
    ]
    assert result == expected