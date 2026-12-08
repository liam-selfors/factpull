# hotdocs-criterion: sha256:2ec81114dcb7f60f14c19e4ba59aabd9d35f963472a1dc8e7f23967c23cc9552
"""AC-PROF-006: find_relationships keeps a name-matched inclusion and drops
an ambiguous, name-unmatched one (covers R-PROF-004)."""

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


def test_ac_prof_006_ambiguous_value_match_without_name_match_is_dropped():
    teams_rows = [["1"], ["2"]]
    groups_rows = [["1"], ["2"]]
    people_rows = [["7", "1", "2"], ["8", "2", "1"]]

    teams = table_profiler.profile_table(
        "teams", "sources/teams.csv", ["team_id"], teams_rows
    )
    groups = table_profiler.profile_table(
        "groups", "sources/groups.csv", ["group_id"], groups_rows
    )
    people = table_profiler.profile_table(
        "people", "sources/people.csv", ["person_id", "team_id", "ref"], people_rows
    )

    profiles = [teams, groups, people]
    rows_by_table = {
        "teams": teams_rows,
        "groups": groups_rows,
        "people": people_rows,
    }

    result = table_profiler.find_relationships(profiles, rows_by_table)

    result = list(result)
    assert [as_tuple(r) for r in result] == [
        ("people", "team_id", "teams", "team_id")
    ]

    expected = table_profiler.Inclusion(
        from_table="people",
        from_column="team_id",
        to_table="teams",
        to_column="team_id",
    )
    assert result == [expected]