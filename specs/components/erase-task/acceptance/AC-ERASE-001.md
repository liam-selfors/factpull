# AC-ERASE-001

Covers: R-ERASE-001
Kind: generated-test

```gherkin
Given a temporary workspace w with factpull.toml (sources ["sources"], [output] target "duckdb", history = false),
  sources/notes.txt holding "Zoë asked for the budget.\n", and a ledger written by fact-ledger's append with run r1,
  observations o1 (entity person "Zoë", attribute "role", value "lead", quote "Zoë asked for the budget", source_id
  "sources/notes.txt") and o2 (entity project "Apollo", attribute "budget", value "10k", quote "the budget is 10k", source_id
  "sources/notes.txt"), and no events; claim-identity's assign run on that ledger; a file w/.factpull/llm/a/b.json holding the
  UTF-8 text "Zoe" + U+0308 + " leads" (a decomposed ë); a file w/notes-copy.md holding "zoë"; and the SHA-256 of every file under w
When main(["erase", "--name", "ZOË", "--workspace", w]) is called
Then it returns 0, no file under w has a different SHA-256, no file was added, and stdout holds, in order, the lines
  "history: none kept", "ledger: 1 observation(s), 1 claim record(s), 0 event(s)", a line starting "  " and holding
  o1's observation_id and "sources/notes.txt: Zoë asked for the budget", "caches: 1 file(s)",
  "still in notes-copy.md: not covered by erase; delete or edit it yourself", "found in sources: sources/notes.txt",
  "remove it from these sources too, or it comes back when they are read again" and
  "Nothing was erased. Run again with --yes to erase it."
And stdout has no line starting "WARNING"

Given the same workspace with 60 more observations whose entity_name is "May" in the ledger
When main(["erase", "--name", "may", "--workspace", w]) is called
Then stdout's first line starts 'WARNING: "may" matches 60 records.' and holds "--key TABLE KEY"

When main(["erase", "--name", "Ada", "--workspace", w]) is called
Then it returns 0 and stdout's last line is "Nothing matches."

When main is called with ["erase", "--workspace", w], ["erase", "--name", "  "], ["erase", "--name", "x", "--key",
  "claim", "k"] and ["erase", "--key", "claim"]
Then each returns 3 with stderr "factpull: usage: factpull erase (--key TABLE KEY | --name TEXT) [--yes] [--workspace
  DIR]\n"
```
