# AC-BUILD-014

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace w whose only source is t.csv ("id,x\n1,a\n"), the fake dmt, and a template
  with main.t (id INTEGER, x VARCHAR)
When main(["build", "--workspace", w]) is called
Then it returns 0, main.t at duckdb_path holds exactly (1, 'a'), no file <duckdb_path>.next exists,
  and <w>/model/profiles.yml names duckdb_path as the path

When t.csv is rewritten as "id,x,extra\n1,a,q\n", the template is replaced by one with
  main.t (id INTEGER, x VARCHAR, extra VARCHAR NOT NULL), and main(["build", "--workspace", w]) is called
Then it returns 0, main.t at duckdb_path holds exactly (1, 'a', 'q'), and no file <duckdb_path>.next exists

When t.csv is rewritten as "id,x,extra\n1,a,q\n2,b,r\n", the fake dmt is made to print
  "NOT NULL constraint failed: t.extra" to stderr and exit 1 on "apply",
  and main(["build", "--workspace", w]) is called
Then it returns 1, stderr contains "factpull: dmt apply failed (exit 1)" and
  "  NOT NULL constraint failed: t.extra", main.t at duckdb_path still holds exactly (1, 'a', 'q'),
  no file <duckdb_path>.next exists, <w>/model/profiles.yml names duckdb_path as the path,
  every file under <w>/model has the bytes it had after the second build, no file under <w>/model
  was added, and <w>/model's parent holds no folder the build created

When t.csv is rewritten as "id,x,extra,city\n1,a,q,Oslo\n", the fake dmt is made to exit 1 on "compile",
  and main(["build", "--workspace", w]) is called
Then it returns 1, every file under <w>/model has the bytes it had after the second build,
  and no file under <w>/model mentions "city"

Given a workspace w2 with no model folder, t.csv ("id\n1\n"), and the fake dmt made to exit 1 on "compile"
When main(["build", "--workspace", w2]) is called
Then it returns 1 and <w2>/model does not exist
```
