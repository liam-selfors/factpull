# AC-PROF-012

Covers: R-PROF-006
Kind: generated-test

```gherkin
Given T = "t" * 62, parent = profile_table(T, "s.json", [T + "_id", "v"], [["1", "a"], ["2", "b"]])
  and child = profile_table(T + ".kids", "s.json", [T + ".kids_id", T + "_id", "w"],
  [["1", "1", "x"], ["2", "1", "y"], ["3", "2", "z"]])
When find_relationships([parent, child], rows_by_table) is called, with each profile's rows under its name
Then parent.name is T and parent.full_name is T,
  parent.primary_key is [shorten_name(T + "_id")],
  child.full_name is T + "_kids", child.primary_key is [shorten_name(T + "_kids_id")],
  and the result is exactly one inclusion from child.name, column shorten_name(T + "_id"),
  to parent.name, column shorten_name(T + "_id")
```
