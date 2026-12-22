# AC-LOG-002

Covers: R-LOG-002
Kind: generated-test

```gherkin
Given a file "access.log" containing
  "10.0.0.1 - frank [10/Oct/2000:13:55:36 -0700] \"GET /deals?id=7 HTTP/1.0\" 200 2326 \"-\" \"curl/7\"\n10.0.0.2 - - [10/Oct/2000:13:56:01 -0700] \"POST /login\" 302 -\n"
When read_log(path) is called
Then it returns LogRead(format="access", records=[
  {"log_line": "1", "host": "10.0.0.1", "ident": None, "user": "frank", "time": "2000-10-10T13:55:36-07:00",
   "method": "GET", "path": "/deals?id=7", "protocol": "HTTP/1.0", "status": "200", "size": "2326",
   "referer": None, "agent": "curl/7"},
  {"log_line": "2", "host": "10.0.0.2", "ident": None, "user": None, "time": "2000-10-10T13:56:01-07:00",
   "method": "POST", "path": "/login", "protocol": None, "status": "302", "size": None,
   "referer": None, "agent": None}],
  written=[{"time": "10/Oct/2000:13:55:36 -0700"}, {"time": "10/Oct/2000:13:56:01 -0700"}])

Given a file "sys.log" containing
  "Mar 30 09:14:02 desk1 pricer[311]: curve loaded\nMar  3 10:00:00 desk1 cron: job done\n"
When read_log(path) is called
Then it returns LogRead(format="syslog", records=[
  {"log_line": "1", "time": "Mar 30 09:14:02", "host": "desk1", "program": "pricer", "pid": "311", "message": "curve loaded"},
  {"log_line": "2", "time": "Mar  3 10:00:00", "host": "desk1", "program": "cron", "pid": None, "message": "job done"}],
  written=[{}, {}])
```
