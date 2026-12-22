# `LogRead`

```json
{"format": "leveled",
 "records": [{"log_line": "1", "time": "2001-03-30 09:14:02.120", "level": "INFO",
              "message": "deal D-101 approved"}],
 "written": [{"time": "2001-03-30 09:14:02,120"}]}
```

`format` is one of `json`, `access`, `syslog`, `leveled`, `logfmt`,
`lines`. `records` are in file order. `written` has one `dict` per
record, at the same index, as the library's "Times" section states.
