# R-TAB-002

**R-TAB-002** — `read_table` on an `.xlsx` file MUST read the named worksheet (the first when `sheet` is `None`), render cells as the interface's "Excel" section states, and return a `Table` named `<file stem>.<sheet name>` whose cells and header follow the "Cells and header" section. `list_sheets` MUST return the workbook's worksheet names in workbook order. A `sheet` that does not exist MUST raise `TableReadError` whose message contains the sheet name.
