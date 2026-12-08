# AC-SCAN-004

Covers: R-SCAN-003
Kind: generated-test

```gherkin
Given a temporary directory d whose subdirectories "a" and "b" do not exist
When each of these is called: main(["init", d/a, d/b]), main(["init", "--force"]),
  main(["scan", "--workspace"]), main(["scan", "extra"]) and main(["scan", "--workspace", d, "extra"])
Then each returns 3 and prints nothing to stdout,
  the init calls print exactly "factpull: usage: factpull init [DIR]\n" to stderr,
  the scan calls print exactly "factpull: usage: factpull scan [--workspace DIR]\n" to stderr,
  and neither d/a nor d/b exists afterwards
```
