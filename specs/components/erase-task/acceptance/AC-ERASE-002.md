# AC-ERASE-002

Covers: R-ERASE-002
Kind: generated-test

```gherkin
Given the workspace of AC-ERASE-001 with history = true, plus w/.factpull/build.json holding "{}", a file w/target.duckdb.next (with
  [output] duckdb_path "target.duckdb"), and a stub of history-eraser's erase that records its calls and returns
  EraseResult(location="h", keys={"customers": ["c1"]}, versions=2, applied=<its apply argument>)
When main(["erase", "--name", "zoë", "--yes", "--workspace", w]) is called
Then it returns 0; the stub was called once with apply False and then once with apply True
And observations.jsonl no longer holds o1's line and still holds o2's byte for byte; claims.jsonl no longer holds o1's
  record; w/.factpull/llm/a/b.json, w/target.duckdb.next and w/.factpull/build.json do not exist; no file under w ends
  ".tmp"
And w/.factpull/erasures.jsonl holds one line whose JSON has keys at, cache_files 1, claim_records 1, events 0,
  factpull, history_versions 2 and observations 1, and none of the files written contains "Zoë", "zoë" or "ZOË"
And stdout's last line is "Run factpull build to rebuild the database without it."

When main(["erase", "--name", "zoë", "--yes", "--workspace", w]) is called again
Then it returns 0, no ledger file changes, and erasures.jsonl gets a second line with observations 0

Given a fresh copy of the workspace and a stub of fact-ledger's remove that raises LedgerError("broken")
When main(["erase", "--name", "zoë", "--yes", "--workspace", w]) is called
Then it returns 1, stderr ends "factpull: broken\nfactpull: erase stopped; run it again to finish\n", and
  claims.jsonl, the cache file and build.json are unchanged
When the stub is removed and the call is made again
Then it returns 0 and the files end as in the first case

Given a fresh copy of the workspace and fp-config's lock_workspace(w) entered by the test
When main(["erase", "--name", "zoë", "--yes", "--workspace", w]) is called
Then it returns 3, stderr is "factpull: another build or erase is running in <w>; try again when it has finished\n",
  and no file under w changes
```
