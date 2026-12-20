# AC-DTASK-001

Covers: R-DTASK-001
Kind: generated-test

```gherkin
Given an empty directory e
When main is called with each of ["discrepancies", "--kind"], ["discrepancies", "--json", "--json"],
  ["discrepancies", "extra"], ["discrepancies", "--bogus"], each with "--workspace", e appended
Then each returns 3, prints nothing to stdout, and prints exactly
  "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n" to stderr

When main is called with each of ["resolve"], ["resolve", "--accept"], ["resolve", "d1"], ["resolve", "d1", "--accept", "--reopen"],
  ["resolve", "d1", "--value"], ["resolve", "d1", "--accept", "x"], each with "--workspace", e appended
Then each returns 3, prints nothing to stdout, and prints exactly
  "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) [--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
  to stderr

Given a workspace whose factpull.toml is fp-config default_config_text() and that has no database file
When main(["discrepancies", "--workspace", <it>]) is called
Then it returns 1 and stderr is "factpull: no database at <its duckdb_path>; run factpull build first\n"

Given a workspace whose factpull.toml sets output.duckdb_path to a DuckDB file holding only main.t (x INTEGER)
When main(["discrepancies", "--workspace", <it>]) is called
Then it returns 1 and stderr is "factpull: no discrepancies in <that path>; build with conversation or document sources first\n"
```
