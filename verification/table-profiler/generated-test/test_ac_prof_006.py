# hotdocs-criterion: sha256:eb8456c404e1028f17785ba4ea77d339bb6ef75c3bacd78260f45c25a1ac4f54
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_prof_006_ambiguous_value_match_without_name_match_is_dropped():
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

    result = table_profiler.find_relationships(profiles, rows_by_table)

    assert isinstance(result, list)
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
    assert result == [expected]