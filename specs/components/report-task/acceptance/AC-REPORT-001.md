# AC-REPORT-001

Covers: R-REPORT-001
Kind: generated-test

```gherkin
Given an empty directory e
When main is called with each of ["report", "--since"], ["report", "--json", "--json"], ["report", "extra"],
  ["report", "--bogus"], ["report", "--since", "2026-02-30"], ["report", "--until", "21-12-2026"],
  ["report", "--since", "2026-12-21", "--until", "2026-12-20"], each with "--workspace", e appended
Then each returns 3, prints nothing to stdout, and prints exactly
  "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--json] [--workspace DIR]\n" to stderr

When main is called with each of ["review", "--below"], ["review", "--below", "0"], ["review", "--below", "1.5"],
  ["review", "--below", "abc"], ["review", "--below", "0.5", "--below", "0.6"], ["review", "x"],
  each with "--workspace", e appended
Then each returns 3, prints nothing to stdout, and prints exactly
  "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n" to stderr

Given a workspace whose factpull.toml is fp-config default_config_text() and that has no database file
When main(["report", "--workspace", <it>]) and main(["review", "--workspace", <it>]) are called
Then each returns 1 and stderr is "factpull: no database at <its duckdb_path>; run factpull build first\n"

Given a workspace whose factpull.toml sets output.duckdb_path to a DuckDB file holding only main.t (x INTEGER)
When main(["report", "--workspace", <it>]) and main(["review", "--workspace", <it>]) are called
Then each returns 1 and stderr is "factpull: no claims in <that path>; build with conversation or document sources first\n"
```
