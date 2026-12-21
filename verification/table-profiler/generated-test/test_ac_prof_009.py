# hotdocs-criterion: sha256:fa925b0952a5a3b6332582f0c6d632c2b4bbcbcf7295a7feede82b9be159f187
"""AC-PROF-009: find_relationships selects inclusions by type compatibility.

Covers: R-PROF-004
"""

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


def test_ac_prof_009_relationships_respect_types_and_empty_columns():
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

    result = table_profiler.find_relationships(profiles, rows_by_table)

    result = list(result)
    assert [_as_tuple(item) for item in result] == [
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
    assert result == expected