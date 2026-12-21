# hotdocs-criterion: sha256:76f03f87895162a525b470a41750a0483c3aaf06dcd9688590b647b73f5a9385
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


def test_ac_prof_006_value_only_match_to_two_row_count_keys_is_dropped():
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
        "people",
        "sources/people.csv",
        ["person_id", "team_id", "ref"],
        people_rows,
    )

    profiles = [teams, groups, people]
    rows_by_table = {
        "teams": [list(r) for r in teams_rows],
        "groups": [list(r) for r in groups_rows],
        "people": [list(r) for r in people_rows],
    }

    result = table_profiler.find_relationships(profiles, rows_by_table)
    result = list(result)

    assert len(result) == 1, [_as_tuple(r) for r in result]
    assert _as_tuple(result[0]) == ("people", "team_id", "teams", "team_id")

    expected = table_profiler.Inclusion(
        from_table="people",
        from_column="team_id",
        to_table="teams",
        to_column="team_id",
    )
    assert [_as_tuple(r) for r in result] == [_as_tuple(expected)]

    # people.ref matches both teams and groups by value only; it must be dropped.
    assert all(field(r, "from_column") != "ref" for r in result)