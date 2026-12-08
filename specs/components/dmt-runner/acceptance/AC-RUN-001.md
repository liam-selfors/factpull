# AC-RUN-001

Covers: R-RUN-001
Kind: generated-test

```gherkin
Given an executable script "fake-dmt" in a temporary directory that prints its arguments
  joined by spaces and the value of environment variable X to stdout, prints "warn" to stderr,
  and exits 3
When run_dmt(project_dir, ["plan", "--offline"], dmt_command=<script path>, env={"X": "42"}) is called
Then the result has args ["plan", "--offline"], exit_code 3, ok False, timed_out False,
  stdout containing "plan --offline" and "42", stderr containing "warn", diagnostics [] and tests None,
  and the script ran with project_dir as its working directory

Given dmt_command "/no/such/dmt"
When run_dmt is called
Then it raises DmtNotFound whose message contains "/no/such/dmt"

Given a script that sleeps 10 seconds
When run_dmt(..., timeout=0.5) is called
Then it returns within 5 seconds with exit_code -1 and timed_out True
```
