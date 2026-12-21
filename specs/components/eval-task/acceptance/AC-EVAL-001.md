# AC-EVAL-001

Covers: R-EVAL-001
Kind: generated-test

```gherkin
Given a temporary directory t holding cases.json
  {"cases": [{"id": "c", "sources": ["a.vtt"], "extraction_keys": ["ek.json"]}]}, a.vtt and ek.json
  ({"expected": [], "noise": []}), the current directory being t, and a build callable that records its calls
When main is called with each of ["eval", "--runs"], ["eval", "--runs", "0"], ["eval", "--runs", "21"],
  ["eval", "--runs", "x"], ["eval", "--out", "a", "--out", "b"], ["eval", "extra"], ["eval", "--bogus"]
Then each returns 3, prints nothing to stdout, prints exactly
  "factpull: usage: factpull eval [--cases FILE] [--out DIR] [--runs N] [--case ID] [--cache DIR]\n" to stderr,
  and build was not called

When main(["eval", "--cases", "missing.json"]) is called
Then it returns 3 and stderr is "factpull: cannot read cases file missing.json\n"

When main(["eval"]) is called
Then it returns 3 and stderr is "factpull: cannot read cases file examples/eval/cases.json\n"

Given t also holds bad.json {"cases": [{"id": "C!", "sources": ["a.vtt"], "extraction_keys": []}]}
When main(["eval", "--cases", "bad.json"]) is called
Then it returns 3 and stderr is "factpull: cannot read cases file bad.json\n"

When main(["eval", "--cases", "cases.json", "--case", "nope"]) is called
Then it returns 3 and stderr is "factpull: no case nope\n"

When main(["eval", "--cases", "cases.json", "--cache", "nodir"]) is called
Then it returns 3 and stderr is "factpull: no cache directory nodir\n"

Given ek.json is removed
When main(["eval", "--cases", "cases.json"]) is called
Then it returns 3, stderr is "factpull: c: no file <t>/ek.json\n" with <t> the absolute path of t, build was not called,
  and no eval-results directory exists in t

When load_cases(<t>/cases.json) is called (ek.json restored)
Then it returns {"cases": [{"id": "c", "sources": [<t>/a.vtt], "extraction_keys": [<t>/ek.json],
  "disagreement_key": None}], "not_scored": []}
```
