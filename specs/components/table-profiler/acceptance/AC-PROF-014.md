# AC-PROF-014

Covers: R-PROF-008
Kind: generated-test

```gherkin
Given r = profile_table("rep.sec", "r.json", ["rep.sec_id", "x"], [["1", "a"], ["2", "b"]])
  and q = profile_table("lines", "l.csv", ["line_no", "qty"], [["10", "1"], ["11", "2"]])
When find_relationships([r, q], rows_by_table) is called, with each profile's rows under its name
Then no inclusion has from_column "qty"

Given e = profile_table("staff", "s.csv", ["code", "boss"], [["7", "9"], ["8", "9"], ["9", "9"]])
  and k = profile_table("teams", "t.csv", ["team", "lead"], [["a", "7"], ["b", "9"]])
When find_relationships([e, k], rows_by_table) is called, with each profile's rows under its name
Then the result includes the inclusion from "teams" column "lead" to "staff" column "code"

Given e and k as above and v = profile_table("visits", "v.csv", ["visit_id", "note"],
  [[str(n), "n" + str(n)] for n in 1..12])
When find_relationships([e, k, v], rows_by_table) is called, with each profile's rows under its name
Then the result still includes the inclusion from "teams" column "lead" to "staff" column "code"
```
