# AC-LOG-001

Covers: R-LOG-001
Kind: generated-test

```gherkin
Given a file "app.log" containing
  "2001-03-30 09:14:02,120 INFO deal D-101 approved\n\n2001-03-30T09:15:00Z [ERROR] pricing failed\nTraceback (most recent call last):\n  File \"x.py\", line 3\n"
When read_log(path) is called
Then it returns LogRead(format="leveled", records=[
  {"log_line": "1", "time": "2001-03-30 09:14:02.120", "time_text": "2001-03-30 09:14:02,120", "level": "INFO", "message": "deal D-101 approved"},
  {"log_line": "3", "time": "2001-03-30T09:15:00Z", "time_text": "2001-03-30T09:15:00Z", "level": "ERROR",
   "message": "pricing failed\nTraceback (most recent call last):\n  File \"x.py\", line 3"}])

Given a file "mixed.log" holding 4 lines "a=1 b=2" and 1 line "plain words"
When read_log(path) is called
Then its format is "logfmt" and its last record is {"log_line": "4", "a": "1", "b": "2", "unparsed": "plain words"}

Given a file "notes.log" holding 2 lines "a=1 b=2" and 3 lines "plain words"
When read_log(path) is called
Then its format is "lines" and it has 5 records

Given a file "empty.log" containing "\n  \n"
When read_log(path) is called
Then it returns LogRead(format="lines", records=[])
```
