# AC-TAB-004

Covers: R-TAB-002
Kind: generated-test

```gherkin
Given the workbook "book.xlsx" with sheets "Summary" and "Orders"
When read_table(path, sheet="Missing") is called
Then it raises TableReadError whose message contains "Missing"
```
