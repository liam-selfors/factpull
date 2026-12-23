# AC-BUILD-028

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given the workspace of AC-BUILD-027 before its first build, and a runner script the test writes, run with sys.executable
  in a child process with FACTPULL_DMT set as in the test, that loads build_task.py and history_store.py from the tool
  root's gen folder by file path, stores the history-store module in sys.modules["history_store"], wraps its record so
  that it calls the original with an on_table callback sending SIGKILL to the child's own process id
  (os.kill(os.getpid(), signal.SIGKILL)) after the first table, and calls main(["build", "--workspace", w])
When the child is run and has ended
Then its return code is -9, the DuckDB file holds the table items with 2 rows, build.json does not exist, and the
  history file does not exist

When main(["build", "--workspace", w]) is then called in the test's own process
Then it returns 0, stdout does not hold "Nothing changed since the last build", its last line starts
  "History: 2 new version(s), 0 deleted, in 1 table(s) -> ", and build.json has "history": true

Given that workspace after that build, with items.csv and the template given the row "3,1", and the child run again
Then after the child ends, build.json is byte-identical to before it, and the history file's build_log holds 1 row
  and its items table 2 rows
And a following main(["build", "--workspace", w]) returns 0 and prints a line starting
  "History: 1 new version(s), 0 deleted, in 1 table(s) -> ", and build_log then holds 2 rows
```
