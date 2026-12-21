# hotdocs-criterion: sha256:164a4953a1a01e2b9f191603e26f410f9d7634a84c6d745f632cc72b7dcd7766
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_prof_006_value_only_match_against_two_tables_is_dropped():
    tables = [
        ("teams", "sources/teams.csv", ["team_id"], [["1"], ["2"]]),
        ("groups", "sources/groups.csv", ["group_id"], [["1"], ["2"]]),
        (
            "people",
            "sources/people.csv",
            ["person_id", "team_id", "ref"],
            [["7", "1", "2"], ["8", "2", "1"]],
        ),
    ]

    profiles = []
    rows_by_table = {}
    for name, source_id, columns, rows in tables:
        profile = table_profiler.profile_table(
            name, source_id, list(columns), [list(r) for r in rows]
        )
        profiles.append(profile)
        rows_by_table[field(profile, "name")] = [list(r) for r in rows]

    # Sanity: the normalized table names are the keys the spec uses.
    assert sorted(rows_by_table) == ["groups", "people", "teams"]

    result = table_profiler.find_relationships(profiles, rows_by_table)

    actual = [
        (
            field(inc, "from_table"),
            field(inc, "from_column"),
            field(inc, "to_table"),
            field(inc, "to_column"),
        )
        for inc in result
    ]
    assert actual == [("people", "team_id", "teams", "team_id")]

    expected = table_profiler.Inclusion(
        from_table="people",
        from_column="team_id",
        to_table="teams",
        to_column="team_id",
    )
    assert list(result) == [expected]