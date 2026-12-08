# AC-DISC-006

Covers: R-DISC-004
Kind: generated-test

```gherkin
Given Sources b.csv (hash "2" * 64) and a.csv (hash "1" * 64) and a state_path
  "run/state.json" under a temporary directory where "run" does not exist
When save_state(sources, state_path) and then compare(sources, state_path) are called
Then the file's text is json.dumps({"a.csv": "1" * 64, "b.csv": "2" * 64}, indent=2, sort_keys=True) + "\n"
  and compare reports both sources unchanged
```
