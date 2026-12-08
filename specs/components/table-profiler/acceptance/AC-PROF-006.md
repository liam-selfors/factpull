# AC-PROF-006

Covers: R-PROF-004
Kind: generated-test

```gherkin
Given profiles made by profile_table for
  "teams" (columns team_id; rows [["1"],["2"]]),
  "groups" (columns group_id; rows [["1"],["2"]]),
  "people" (columns person_id, team_id, ref; rows [["7","1","2"],["8","2","1"]])
  and rows_by_table holding the same rows
When find_relationships(profiles, rows_by_table) is called
Then it returns exactly [Inclusion(from_table="people", from_column="team_id",
  to_table="teams", to_column="team_id")]
  (people.ref matches both teams and groups by value and neither by name, so it is dropped)
```
