# AC-RUN-004

Covers: R-RUN-004
Kind: generated-test

```gherkin
Given a fake dmt script that appends its first argument to a log file and exits 1 when that
  argument is "apply", else 0, printing "Tests: 2 passed, 0 failed, 0 errored" for "test"
When build(project_dir, dmt_command=<script>) is called
Then it returns 3 results with args ["compile"], ["plan"], ["apply"], the last with ok False,
  and the log holds exactly "compile", "plan", "apply"

Given the same script changed to exit 0 for every argument
When build is called
Then it returns 4 results, the fourth with args ["test"] and tests.passed 2
```
