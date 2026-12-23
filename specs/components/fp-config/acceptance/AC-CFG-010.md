# AC-CFG-010

Covers: R-CFG-006
Kind: generated-test

```gherkin
Given a temporary directory w with no .factpull folder
When "with lock_workspace(w):" is entered
Then w/.factpull/lock exists, and entering lock_workspace(w) again inside it raises WorkspaceBusy whose message is
  "another build or erase is running in <w>; try again when it has finished"
And after the outer one is left, lock_workspace(w) can be entered again, and w/.factpull/lock still exists

When a child process (subprocess with sys.executable) loads fp_config.py by file path, enters lock_workspace(w), prints
  "locked", flushes and sleeps 30 seconds, and the test waits for that line
Then lock_workspace(w) in the test raises WorkspaceBusy

When the child is killed with SIGKILL by its process id and has ended
Then lock_workspace(w) can be entered
```
