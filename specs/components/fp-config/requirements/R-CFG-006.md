# R-CFG-006

**R-CFG-006** — `lock_workspace` MUST hold an exclusive, non-waiting lock on `<workspace>/.factpull/lock` for as long as it is entered, raise `WorkspaceBusy` with the interface's message when the lock is already held, and release it on leaving or when the process ends.
