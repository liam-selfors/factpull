# AC-EVAL-005

Covers: R-EVAL-005 R-EVAL-002
Kind: generated-test

```gherkin
Given the directory t, the cases, keys, cache and build callable of AC-EVAL-004
When main(["eval", "--cases", "cases.json", "--out", "out"], build=build, now=lambda: "2026-12-21T16:00:00Z") is called
Then out/results.md holds, in this order, the lines
  "# Factpull evaluation",
  "Factpull <factpull from results.json>, 3 runs per case, finished 2026-12-21T16:00:00Z.",
  "| c | 1 | 66.7% | 0.0% to 100.0% | 0.0 | n/a |",
  "| c | 1 | 100.0% | 1.7 | 83.3% | 66.7% | 2 of 3 |",
  "| c | value_conflict | 1 | 0 | 1 | 0 |", "| c | contradiction | 1 | 0 | 0 | 1 |", "| c | cross_source | 3 | 3 | 0 | 0 |",
  "| c | every flag | 3 | 100.0% | 50.0% | 33.3% |", "| c | majority | 1 | 100.0% | 100.0% | 100.0% |",
  "- c `d7` contradiction: decision | case | colour | red | red / blue (1 of 3 runs)" and "- logs/x.log: No key."
And it holds no line starting with "Failed runs:"

Given a build callable that behaves as in AC-EVAL-004 but returns 2 on its second call
When main(["eval", "--cases", "cases.json", "--out", "out2"], build=build) is called
Then it returns 1, stdout holds the line "c run 2/3: failed (exit 2)", cases[0]["runs"][1] of out2/results.json is
  {"run": 2, "ok": False, "exit_code": 2}, its summary's ok_runs is 2,
  and out2/results.md holds the line "Failed runs: c run 2 (exit 2)" right after the "Factpull …" line and an empty line

When main(["eval", "--cases", "cases.json", "--out", "out3", "--runs", "1", "--case", "c"], build=<a callable returning 0
  that creates no database>) is called
Then it returns 1, stdout holds "c run 1/1: failed (exit 0)", and out3/results.md's "Unlabelled flags" section is "None."
```
