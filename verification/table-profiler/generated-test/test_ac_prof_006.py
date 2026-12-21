# hotdocs-criterion: sha256:3e4aacb657f91eeef9a42062d5e9d4b20fc3c9b81c85dd7a61cdf1a248400b69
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
        "teams": [list(r) for r in teams_rows],
        "groups": [list(r) for r in groups_rows],
        "people": [list(r) for r in people_rows],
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