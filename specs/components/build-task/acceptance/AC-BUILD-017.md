# AC-BUILD-017

Covers: R-BUILD-006
Kind: generated-test

```gherkin
Given a workspace w whose only source is t.csv ("id,x\n1,a\n"), the fake dmt, and a template with
  main.t (id INTEGER, x VARCHAR), and main(["build", "--workspace", w]) has returned 0
And the test has then created, in duckdb_path, a table main.notes (n VARCHAR) holding ('mine'),
  a view main.t_view as "select * from main.t", and a schema scratch holding a table scratch.dmt_x (n INTEGER)
And t.csv is rewritten as "id,x\n1,a\n2,b\n"
When main(["build", "--workspace", w]) is called
Then it returns 3, stdout is empty, stderr is exactly
  "factpull: <duckdb_path> holds objects Factpull did not create: main.notes (table), main.t_view (view), scratch (schema), scratch.dmt_x (table)\n"
  followed by "factpull: keep your own tables and views in a separate database file that attaches this one read-only,
  ATTACH '<duckdb_path>' AS factpull (READ_ONLY), or run factpull build --replace to drop them\n" (one line),
  the dmt log holds "compile", "plan", "apply", "test" once only, main.t holds exactly (1, 'a'),
  main.notes holds exactly ('mine'), no file <duckdb_path>.next exists, and <w>/.factpull/build.json
  is byte-for-byte what the first build wrote

When main(["build", "--replace", "--workspace", w]) is then called
Then it returns 0, stdout's first line is
  "Replacing 4 object(s) Factpull did not create: main.notes (table), main.t_view (view), scratch (schema),
  scratch.dmt_x (table)" (one line),
  main.t at duckdb_path holds exactly (1, 'a') and (2, 'b'), and duckdb_path has no table main.notes,
  no view main.t_view and no schema scratch

When t.csv is rewritten as "id,x\n1,a\n2,b\n3,c\n" and main(["build", "--workspace", w]) is called
Then it returns 0 and stdout has no line starting with "Replacing"
```
