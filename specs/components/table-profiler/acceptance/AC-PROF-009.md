# AC-PROF-009

Covers: R-PROF-004
Kind: generated-test

```gherkin
Given profiles made by profile_table for
  "codes" (columns code; rows [["1"],["2"],["x"]]),
  "users" (columns user_id; rows [["1"],["2"]]),
  "logins" (columns login_id, user_id, code; rows [["7","1","1"],["8","2","x"]]),
  "empty" (columns empty_id, user_id; rows [])
  and rows_by_table holding the same rows
When find_relationships(profiles, rows_by_table) is called
Then it returns exactly
  [Inclusion("logins", "code", "codes", "code"), Inclusion("logins", "user_id", "users", "user_id")]
  (codes.code is string(16) and users.user_id is integer, so logins.user_id, an integer,
   can only point at users; empty.user_id has no values, so it points nowhere)
```
