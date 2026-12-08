# AC-SCAN-005

Covers: R-SCAN-004
Kind: generated-test

```gherkin
Given an empty temporary directory r, which has no gen subdirectory, and a temporary directory d
When main(["init", d/ws], repo_root=r) is called
Then it returns 0 and d/ws/factpull.toml exists,
  because fp-config was loaded from the tool root (the parent of the gen directory holding scan_task.py)

When main(["scan", "--workspace", d/ws], repo_root=r) is called
Then it returns 0 and the last stdout line is "0 new, 0 changed, 0 unchanged, 0 removed"
```
