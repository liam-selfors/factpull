# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `log_reader.py`.

```
class LogRead
read_log(path: str, *, repo_root: str = ".") -> LogRead
class LogReadError(Exception)
```

`LogRead` is a dataclass (`eq=True`) defined in this module, with the
fields of `interface/data/LogRead.md` (`format: str`, `records:
list[dict]`, `written: list[dict]`), built by keyword. `read_log` raises `LogReadError` only
when the file cannot be opened.

## Lines

The text is `text-decoder` `read_text(path)` (D13), reached through
dependency loading with `repo_root`: UTF-8, UTF-16 or cp1252, with any
byte-order mark dropped and every byte it cannot read a lone surrogate,
which `table-ingest` replaces. Lines are split on `\n`, and a
trailing `\r` is removed from each. Line numbers are 1-based over all
lines, blank or not. A line is *blank* when it is empty after stripping
whitespace; blank lines are ignored everywhere.

## Formats

Each format matches one line at a time. Matching uses Python's `re` with
`fullmatch` on the line with trailing whitespace removed.

| Format | A line matches when | Fields, in this order |
| --- | --- | --- |
| `json` | it starts with `{` and parses with `json.loads` (with `parse_int`, `parse_float` and `parse_constant` returning the literal text) into a `dict` | the parsed object's keys, in order |
| `access` | `(?P<host>\S+) (?P<ident>\S+) (?P<user>\S+) \[(?P<time>[^\]]+)\] "(?P<method>[A-Z]+) (?P<path>\S+)(?: (?P<protocol>[^"]*))?" (?P<status>\d{3}) (?P<size>\d+\|-)(?: "(?P<referer>[^"]*)" "(?P<agent>[^"]*)")?` | `host`, `ident`, `user`, `time`, `method`, `path`, `protocol`, `status`, `size`, `referer`, `agent` |
| `syslog` | `(?P<time>[A-Z][a-z]{2} [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2}) (?P<host>\S+) (?P<program>[^\s\[:]+)(?:\[(?P<pid>[0-9]+)\])?: (?P<message>.*)` | `time`, `host`, `program`, `pid`, `message` |
| `leveled` | `(?P<time>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.,][0-9]+)?(?:Z\|[+-][0-9]{2}:?[0-9]{2})?)\s+\[?(?P<level>TRACE\|DEBUG\|INFO\|NOTICE\|WARN\|WARNING\|ERROR\|SEVERE\|FATAL\|CRITICAL)\]?\s+(?P<message>.*)` | `time`, `level`, `message` |
| `logfmt` | the whole line is two or more pairs `key=value` separated by runs of whitespace, `key` matching `[A-Za-z_][A-Za-z0-9_.-]*` and `value` either `"` … `"` (inside, `\"` is `"` and `\\` is `\`) or a run of non-whitespace characters, possibly empty | the keys in line order; a repeated key keeps its first position and its last value |

(`\|` in the table is a literal `|` in the pattern.) In `access`, a field
whose text is `-` is `None`; in every regex format a group that did not
take part is `None`.

## Times

In `access` and `leveled`, `time` is written in ISO 8601 form, so the
table profiler types it as a timestamp:

- `access`: `DD/Mon/YYYY:HH:MM:SS ±HHMM`, `Mon` one of `Jan` … `Dec`,
  becomes `YYYY-MM-DDTHH:MM:SS±HH:MM` (`10/Oct/2000:13:55:36 -0700` is
  `2000-10-10T13:55:36-07:00`).
- `leveled`: a `,` before the fraction becomes `.` and an offset `±HHMM`
  becomes `±HH:MM`; everything else stays as written (`2001-03-30
  09:14:02,120` is `2001-03-30 09:14:02.120`).

A time that does not have that shape, or is not a valid date-time (a
valid calendar date, hour 00–23, minute and second 00–59, offset hour
00–23 and minute 00–59), stays as written in `time` too.

`written` has one `dict` per record, at the same index: when this
section rewrote the record's `time`, `{"time": <the text the line
wrote>}` (`{"time": "10/Oct/2000:13:55:36 -0700"}`); else `{}`. Only the
time is listed: a `-` read as `None` and a quoted value read without its
quotes are not. It is not part of the record, so it is never loaded
as a column; it lets provenance quote the line.

`syslog` times stay as written. They have no year and no zone, and a
build must produce the same rows from the same file, so neither the
file's date nor today's date may supply the year; the column stays
text.

## Detection

The *sample* is the first 200 non-blank lines. Of `json`, `access`,
`syslog`, `leveled` and `logfmt`, the format is the one that matches the
most sample lines, the earlier in that order on a tie, provided it
matches at least half of them (`matches * 2 >= len(sample)`). Otherwise,
or when the file has no non-blank line, it is `lines`. (Half, not all:
continuation lines such as stack traces do not match.)

## Records

Each record starts with the key `log_line`, the line number of its first
line as text, followed by its fields; a field named `log_line` in a JSON
line is dropped.

- `lines`: every non-blank line is a record with `log_line` and
  `message`, the line with trailing whitespace removed.
- Any other format: a matching line starts a new record. A non-blank line
  that does not match is a *continuation*: it is appended, with trailing
  whitespace removed and preceded by `\n`, to the previous record's
  `message` for `syslog` and `leveled`, or to its `unparsed` field for
  `json`, `access` and `logfmt` (created as the line itself on the first
  continuation, at the end of the record). A continuation before the
  first record becomes a record of its own with `log_line` and `message`
  (`syslog`, `leveled`) or `unparsed` (other formats), and the next
  continuations join it.

## Test fixtures

Tests write their input files into pytest's `tmp_path`.
