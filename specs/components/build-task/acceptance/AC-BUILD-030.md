# AC-BUILD-030

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace w with items.csv ("id\n1\n") and the fake dmt, and fp-config's lock_workspace(w) entered by the test
When main(["build", "--workspace", w]) is called
Then it returns 3, stderr is "factpull: another build or erase is running in <w>; try again when it has finished\n",
  the dmt log does not exist, and there is no DuckDB file
When the test leaves the lock and main(["build", "--workspace", w]) is called
Then it returns 0
```
