# AC-TAB-003

Covers: R-TAB-002
Kind: generated-test

```gherkin
Given a workbook "book.xlsx", made with openpyxl, with sheets "Summary" (empty) and
  "Orders" whose rows are: an all-empty row; ["id", "when", "total", "paid", "day"];
  [1, datetime(2025, 3, 1, 0, 0), 12.5, True, date(2025, 3, 2)];
  [2.0, datetime(2025, 3, 1, 9, 30, 0), 7, False, None]
When read_table(path, sheet="Orders") is called
Then it returns Table(name="book.Orders", columns=["id", "when", "total", "paid", "day"],
  rows=[["1", "2025-03-01", "12.5", "true", "2025-03-02"],
        ["2", "2025-03-01T09:30:00", "7", "false", None]])
  and list_sheets(path) returns ["Summary", "Orders"]
```
