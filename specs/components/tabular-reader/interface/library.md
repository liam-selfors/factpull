# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `tabular_reader.py`.

```
class Table
read_table(path: str, sheet: str | None = None, *, repo_root: str = ".") -> Table
list_sheets(path: str) -> list[str]
class TableReadError(Exception)
```

`Table` is a dataclass (`eq=True`) defined in this module, with the
fields of `interface/data/Table.md` (`name: str`, `columns: list[str]`,
`rows: list[list[str | None]]`, and `lines: list[int]` declared as
`field(default_factory=list, compare=False)`), built by keyword.
`lines[i]` is where data row `i` is in the file: for delimited text the
1-based line on which the row starts (a quoted cell may span lines), for
Excel the worksheet's 1-based row number. Skipped blank lines and rows
are counted, so `lines` points at the file's own lines.

## Files by extension

The extension, compared case-insensitively, decides the reader: `.csv`
and `.tsv` are delimited text, `.xlsx` is Excel. Any other extension
raises `TableReadError` whose message contains `unsupported`.

## Delimited text

- The text is `text-decoder` `read_text(path)` (D13), reached through
  dependency loading with `repo_root`: UTF-8, UTF-16 or cp1252, with any
  byte-order mark dropped and every byte it cannot read a lone
  surrogate, which `table-ingest` replaces.
- The delimiter is `\t` for `.tsv`. For `.csv` it is whichever of `,`,
  `;`, `\t`, `|` occurs most often in the first line, outside double
  quotes, with ties broken in that order; `,` when none occurs.
- Rows are read with `csv.reader` (called as `csv.reader`, so tests can
  replace it). Quoting follows Python's `csv` module defaults (`"` quotes, doubled to
  escape).
- The `csv` module's field size limit is raised to `2**31 - 1` before
  reading, so one cell may hold any text that fits in memory. Any other
  `csv.Error` raises `TableReadError` whose message contains the file
  name and the `csv` module's message.
- Lines containing only delimiters and whitespace, and empty lines, are
  skipped. The first remaining row is the header.

## Excel

- `sheet` names the worksheet; `None` means the first worksheet.
- Rows whose cells are all empty are skipped; the first remaining row is
  the header.
- A cell is rendered as text: `None` stays `None`; `True`/`False` become
  `"true"`/`"false"`; an `int`, or a `float` with no fractional part,
  becomes its integer digits (`3.0` becomes `"3"`); another `float`
  becomes `repr(value)`; a `datetime` with time 00:00:00 becomes
  `YYYY-MM-DD`, any other `datetime` becomes `YYYY-MM-DDTHH:MM:SS`; a
  `date` becomes `YYYY-MM-DD`; anything else becomes `str(value)`.

## Cells and header (both formats)

- Every cell is stripped of surrounding whitespace; an empty cell becomes
  `None`.
- A header cell that is `None` becomes `column_<n>`, with `n` its 1-based
  position. A header name that repeats an earlier one gets `_2`, `_3`, …
  appended (the first occurrence keeps its name).
- A data row shorter than the header is padded with `None`. A row longer
  than the header extends the header with `column_<n>` names, and earlier
  rows are padded with `None` for the new columns.

## Test fixtures

Tests write their input files into pytest's `tmp_path`. Excel workbooks
are built with `openpyxl` (also the component's reader): a workbook named
in a criterion is created with `openpyxl.Workbook()`, its default sheet
removed, then the listed sheets created in the listed order with the
listed names; a sheet whose rows the criterion does not give holds the
single header row `id`, `name`.
