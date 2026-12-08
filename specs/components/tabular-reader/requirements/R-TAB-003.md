# R-TAB-003

**R-TAB-003** — `read_table` MUST raise `TableReadError` whose message contains `unsupported` for any extension other than `.csv`, `.tsv` and `.xlsx`, and whose message contains `empty` when the file has no header row after skipping blank lines or rows. A file with a header and no data rows MUST return a `Table` with `rows` `[]`.
