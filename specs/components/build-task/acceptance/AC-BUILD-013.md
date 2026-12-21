# AC-BUILD-013

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace whose only source is t.csv ("id\n1\n"), a fake dmt that logs its first argument,
  and a DuckDB file in which the test has created main.t (id INTEGER)
When main(["build", "--workspace", w]) is called twice
Then both calls return 0, the second prints exactly "Nothing changed since the last build",
  the dmt log holds "compile", "plan", "apply", "test" once only, and <w>/.factpull/build.json
  is a JSON object whose config_sha256 is the SHA-256 of <w>/factpull.toml

When main(["build", "--force", "--workspace", w]) is then called
Then it returns 0 and the dmt log holds the four commands twice

When t.csv is then rewritten as "id\n1\n2\n" and main(["build", "--workspace", w]) is called
Then it returns 0 and the dmt log holds the four commands three times

When factpull.toml then has a comment line appended and main(["build", "--workspace", w]) is called
Then it returns 0 and the dmt log holds the four commands four times

When a file <w>/.factpull/ledger/notes.txt is then created holding "x"
  and main(["build", "--workspace", w]) is called
Then it returns 0 and the dmt log holds the four commands five times, and a further
  main(["build", "--workspace", w]) prints "Nothing changed since the last build"
```
