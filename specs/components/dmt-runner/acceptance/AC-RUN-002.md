# AC-RUN-002

Covers: R-RUN-002
Kind: generated-test

```gherkin
Given the text
  "Compiling...\nmodels/factpull.yml:12: error E104: unknown ref 'ghosts'\nNone:None: warning W001: no description\n1 error(s), 1 warning(s)\n"
When parse_diagnostics(text) is called
Then it returns [Diagnostic(path="models/factpull.yml", line=12, severity="error", code="E104",
  message="unknown ref 'ghosts'"), Diagnostic(path=None, line=None, severity="warning", code="W001",
  message="no description")]
```
