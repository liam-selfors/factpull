# hotdocs-criterion: sha256:fa36f5234e6e6fb97376267c346fc17df345860ddbd082e418ae7908ded6a108
"""AC-PROF-009: find_relationships links by type-compatible inclusion and
names, ignoring tables whose columns have no values."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _as_tuple(inclusion):
    return (
        field(inclusion, "from_table"),
        field(inclusion, "from_column"),
        field(inclusion, "to_table"),
        field(inclusion, "to_column"),
    )


def test_ac_prof_009_find_relationships_type_compatible_and_empty():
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
            name, "sources/" + name + ".csv", columns, rows
        )
        profiles.append(profile)
        rows_by_table[field(profile, "name")] = [list(r) for r in rows]

    # Sanity: normalized names are unchanged for these simple names.
    assert sorted(rows_by_table) == ["codes", "empty", "logins", "users"]

    result = table_profiler.find_relationships(profiles, rows_by_table)
    result = list(result)

    expected = [
        ("logins", "code", "codes", "code"),
        ("logins", "user_id", "users", "user_id"),
    ]
    assert [_as_tuple(i) for i in result] == expected

    # Also check equality against Inclusion objects built by keyword.
    expected_objs = [
        table_profiler.Inclusion(
            from_table="logins", from_column="code",
            to_table="codes", to_column="code",
        ),
        table_profiler.Inclusion(
            from_table="logins", from_column="user_id",
            to_table="users", to_column="user_id",
        ),
    ]
    assert result == expected_objs