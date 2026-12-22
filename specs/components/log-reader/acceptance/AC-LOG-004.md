# AC-LOG-004

Covers: R-LOG-003
Kind: generated-test

```gherkin
Given a file "trace.log" containing
  "starting up\n2001-03-30 09:14:02 WARN slow quote\n2001-03-30 09:14:03 INFO ok\n2001-03-30 09:14:04 INFO done\n"
When read_log(path) is called
Then it returns LogRead(format="leveled", records=[
  {"log_line": "1", "message": "starting up"},
  {"log_line": "2", "time": "2001-03-30 09:14:02", "time_text": "2001-03-30 09:14:02", "level": "WARN", "message": "slow quote"},
  {"log_line": "3", "time": "2001-03-30 09:14:03", "time_text": "2001-03-30 09:14:03", "level": "INFO", "message": "ok"},
  {"log_line": "4", "time": "2001-03-30 09:14:04", "time_text": "2001-03-30 09:14:04", "level": "INFO", "message": "done"}])

Given a file "plain.log" whose bytes are "first line  \r\n\xff second\r\n"
When read_log(path) is called
Then it returns LogRead(format="lines", records=[
  {"log_line": "1", "message": "first line"},
  {"log_line": "2", "message": "\ufffd second"}])
```
