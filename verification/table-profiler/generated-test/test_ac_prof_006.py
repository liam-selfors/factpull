# hotdocs-criterion: sha256:a43ab3ac23e9697df3c691a574d8e9ccaa4b952e35f058a297ac708b4443ce25
"""AC-PROF-006: find_relationships keeps only name-matched or unambiguous inclusions."""

import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_prof_006_ambiguous_value_match_is_dropped():
    teams_rows = [["1"], ["2"]]
    groups_rows = [["1"], ["2"]]
    people_rows = [["7", "1", "2"], ["8", "2", "1"]]

    teams = table_profiler.profile_table("teams", "sources/teams.csv", ["team_id"], teams_rows)
    groups = table_profiler.profile_table("groups", "sources/groups.csv", ["group_id"], groups_rows)
    people = table_profiler.profile_table(
        "people", "sources/people.csv", ["person_id", "team_id", "ref"], people_rows
    )

    profiles = [teams, groups, people]
    rows_by_table = {
        "teams": [list(r) for r in teams_rows],
        "groups": [list(r) for r in groups_rows],
        "people": [list(r) for r in people_rows],
    }

    result = table_profiler.find_relationships(profiles, rows_by_table)
    result = list(result)

    got = [
        (
            field(inc, "from_table"),
            field(inc, "from_column"),
            field(inc, "to_table"),
            field(inc, "to_column"),
        )
        for inc in result
    ]
    assert got == [("people", "team_id", "teams", "team_id")]

    expected = table_profiler.Inclusion(
        from_table="people", from_column="team_id", to_table="teams", to_column="team_id"
    )
    if not isinstance(result[0], dict):
        assert result == [expected]