# hotdocs-criterion: sha256:37969fb62b33ef9aa7b91336e92a2f8f173af0b511f851291e21632cdbd9840f
import table_profiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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