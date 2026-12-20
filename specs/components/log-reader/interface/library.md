# Library

One module file, `log_reader.py`.

```
class LogRead
read_log(path: str) -> LogRead
class LogReadError(Exception)
```

`LogRead` is a dataclass (`eq=True`) defined in this module, with the
fields of `interface/data/LogRead.md` (`format: str`, `records:
list[dict]`), built by keyword. `read_log` raises `LogReadError` only
when the file cannot be opened.

## Lines

Bytes are decoded as UTF-8 with undecodable bytes replaced by U+FFFD; a
leading byte-order mark is dropped. Lines are split on `\n`, and a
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
