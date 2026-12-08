# hotdocs-criterion: sha256:ba4d0c8293869a61380301f280754859c3937fdf45ed3262060c1c03dc47070c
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


def test_ac_prof_009_find_relationships_matches_types_and_skips_empty():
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
            name, "sources/" + name + ".csv", columns, [list(r) for r in rows]
        )
        profiles.append(profile)
        rows_by_table[field(profile, "name")] = [list(r) for r in rows]

    result = table_profiler.find_relationships(profiles, rows_by_table)

    assert isinstance(result, list)
    actual = [_as_tuple(inc) for inc in result]
    expected = [
        ("logins", "code", "codes", "code"),
        ("logins", "user_id", "users", "user_id"),
    ]
    assert actual == expected