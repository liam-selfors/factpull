# AC-FPCLI-001

Covers: R-FPCLI-001
Kind: generated-test

```gherkin
Given a temporary tool root with gen/build-task/build_task.py whose main records (argv, repo_root)
  and returns 7, and gen/scan-task/scan_task.py whose main returns None
When main(["build", "--workspace", "w"], tool_root=root) and main(["scan"], tool_root=root) are called
Then they return 7 and 0, the recorded call was (["build", "--workspace", "w"], root),
  and verbs() returns 12 tuples whose verbs are ["init", "scan", "build", "query", "discrepancies", "resolve",
  "report", "review", "history", "eval", "export", "erase"], "discrepancies" and "resolve" with component "discrepancy-task",
  "report", "review" and "history" with component "report-task", "eval" with component "eval-task", "export" with component "export-task", and "erase" with component "erase-task"
```
