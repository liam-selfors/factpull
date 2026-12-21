# R-TAB-005

**R-TAB-005** — `read_table` on delimited text MUST read cells of any length that fits in memory, and MUST raise `TableReadError` naming the file for any `csv.Error`, never the `csv.Error` itself.
