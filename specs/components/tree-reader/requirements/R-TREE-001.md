# R-TREE-001

**R-TREE-001** — `read_tree` on a `.json`, `.jsonl` or `.ndjson` file MUST decode and parse it exactly as the interface's "JSON and JSON Lines" section states, returning numbers and constants as their literal text, and MUST raise `TreeReadError` whose message contains `invalid JSON` and the 1-based line of the error for a parse error.
