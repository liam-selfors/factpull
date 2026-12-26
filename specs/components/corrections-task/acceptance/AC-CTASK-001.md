# AC-CTASK-001

Covers: R-CTASK-001
Kind: generated-test

```gherkin
Given a workspace w with an empty factpull.toml, and discrepancy-task's statements replaced by a stub that records its
  calls and returns []
When main is called with each of ["corrections"], ["corrections", "list"], ["corrections", "export", "x.csv"],
  ["corrections", "export", "--claim"], ["corrections", "export", "--file", "a.csv", "--file", "b.csv"],
  ["corrections", "apply"], ["corrections", "apply", "a.csv", "b.csv"] and ["corrections", "apply", "a.csv", "--bogus"],
  each with "--workspace", w appended
Then each returns 3, prints nothing to stdout, prints exactly
  "factpull: usage: factpull corrections export [--claim ID] [--source SOURCE] [--file FILE] [--workspace DIR] | factpull corrections apply FILE [--note NOTE] [--actor ACTOR] [--skip-stale] [--workspace DIR]\n"
  to stderr, and the stub was never called

When main(["corrections", "apply", "sheet.xlsx", "--workspace", w]) is called
Then it returns 3 and stderr is "factpull: sheet.xlsx is not a .csv file; save the sheet as CSV (UTF-8)\n"

When main(["corrections", "apply", <the path of a .csv file that does not exist>, "--workspace", w]) is called
Then it returns 1 and stderr is one line that starts "factpull: " and names that path

When main(["corrections", "export", "--workspace", w]) is called
Then it returns 1, stdout is empty and stderr is "factpull: no statement to export\n"

Given the stub raises discrepancy-task's TaskError("no database at x; run factpull build first") with code 1 instead
When main(["corrections", "export", "--workspace", w]) is called
Then it returns 1 and stderr is "factpull: no database at x; run factpull build first\n"
```
