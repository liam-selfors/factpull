# AC-BUILD-024

Covers: R-BUILD-001
Kind: generated-test

```gherkin
Given a workspace w (duckdb target, [model] provider "none") whose only source is t.csv ("id\n1\n"),
  a template with main.t (id INTEGER), and a first build with the fake dmt that returned 0,
  then a file "keep.txt" written into the project folder and the database file's bytes noted
When, for each of "compile", "plan", "apply" and "test" in turn, the fake dmt exits 1 on that
  argument and main(["build", "--workspace", w, "--force"]) is called
Then it returns 1 each time; for "compile", "plan" and "apply" the project folder still holds
  keep.txt, the database file's bytes are unchanged, and the database's folder holds no file whose name ends in ".next" or ".next.wal";
  for "test", stdout contains "Build finished with failing tests" and no file whose name ends in
  ".next" is left (the next database was swapped in)

Given the same workspace after its first build, with its project folder and database file deleted
When the fake dmt exits 1 on "compile" and the build is run with "--force"
Then it returns 1 and the project folder does not exist
```
