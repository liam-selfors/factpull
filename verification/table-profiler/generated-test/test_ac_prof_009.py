# hotdocs-criterion: sha256:38720eba0c23127d8460dc0269877941e6744c66952644625000b4cdadc4256a
"""AC-PROF-009: find_relationships returns exactly the type-compatible inclusions,
sorted by (from_table, from_column)."""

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


def test_ac_prof_009_relationships_respect_types_and_empty_tables():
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

    result = table_profiler.find_relationships(profiles, rows_by_table)

    assert isinstance(result, list)
    got = [as_tuple(inclusion) for inclusion in result]
    assert got == [
        ("logins", "code", "codes", "code"),
        ("logins", "user_id", "users", "user_id"),
    ]