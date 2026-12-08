# AC-RUN-003

Covers: R-RUN-003
Kind: generated-test

```gherkin
Given the text
  "PASS not_null__t__id\nFAIL foreign_key__o__fk (3 violating rows)\nERROR unique__t__e: boom\nTests: 1 passed, 1 failed, 1 errored\n"
When parse_test_summary(text) is called
Then it returns TestSummary(passed=1, failed=1, errored=1,
  failed_tests=["foreign_key__o__fk"], errored_tests=["unique__t__e"])

Given the text "0 error(s), 0 warning(s)\n"
When parse_test_summary(text) is called
Then it returns None
```
