# hotdocs-criterion: sha256:b4127e43824e0a13cd6b4ef53fde1e50f7986e44a046de89277240473950afea
"""AC-PROF-009: find_relationships returns exactly the type-compatible,
value-included relationships, sorted by (from_table, from_column)."""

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


def test_ac_prof_009_find_relationships_respects_types_and_empty_tables():
    tables = {
        "codes": (["code"], [["1"], ["2"], ["x"]]),
        "users": (["user_id"], [["1"], ["2"]]),
        "logins": (
            ["login_id", "user_id", "code"],
            [["7", "1", "1"], ["8", "2", "x"]],
        ),
        "empty": (["empty_id", "user_id"], []),
    }

    profiles = []
    rows_by_table = {}
    for name, (columns, rows) in tables.items():
        profile = table_profiler.profile_table(
            name, "sources/" + name + ".csv", list(columns), [list(r) for r in rows]
        )
        profiles.append(profile)
        rows_by_table[field(profile, "name")] = [list(r) for r in rows]

    # Sanity: the normalized names are unchanged, so rows_by_table keys match.
    assert sorted(rows_by_table) == ["codes", "empty", "logins", "users"]

    result = table_profiler.find_relationships(profiles, rows_by_table)

    actual = [as_tuple(inc) for inc in result]
    assert actual == [
        ("logins", "code", "codes", "code"),
        ("logins", "user_id", "users", "user_id"),
    ]

    expected = [
        table_profiler.Inclusion(
            from_table="logins",
            from_column="code",
            to_table="codes",
            to_column="code",
        ),
        table_profiler.Inclusion(
            from_table="logins",
            from_column="user_id",
            to_table="users",
            to_column="user_id",
        ),
    ]
    assert list(result) == expected