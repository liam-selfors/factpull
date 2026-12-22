# AC-LOG-005

Covers: R-LOG-004
Kind: generated-test

```gherkin
Given a file "zones.log" containing
  "2001-03-30 09:14:02,5+0530 INFO one\n2001-03-30T09:14:03-0800 INFO two\n2001-02-30 09:14:04,000 INFO three\n"
When read_log(path) is called
Then its format is "leveled" and its records' "time" and "time_text" are
  ("2001-03-30 09:14:02.5+05:30", "2001-03-30 09:14:02,5+0530"),
  ("2001-03-30T09:14:03-08:00", "2001-03-30T09:14:03-0800") and
  ("2001-02-30 09:14:04,000", "2001-02-30 09:14:04,000")

Given a file "web.log" containing
  "10.0.0.1 - - [31/Dec/1999:23:59:59 +0000] \"GET / HTTP/1.1\" 200 5\n10.0.0.1 - - [31/Feb/2000:10:00:00 +0000] \"GET / HTTP/1.1\" 200 5\n10.0.0.1 - - [10/oct/2000:10:00:00 +0000] \"GET / HTTP/1.1\" 200 5\n10.0.0.1 - - [10/Oct/2000:10:00:00 +2400] \"GET / HTTP/1.1\" 200 5\n"
When read_log(path) is called
Then its format is "access" and its records' "time" and "time_text" are
  ("1999-12-31T23:59:59+00:00", "31/Dec/1999:23:59:59 +0000"),
  ("31/Feb/2000:10:00:00 +0000", "31/Feb/2000:10:00:00 +0000"),
  ("10/oct/2000:10:00:00 +0000", "10/oct/2000:10:00:00 +0000") and
  ("10/Oct/2000:10:00:00 +2400", "10/Oct/2000:10:00:00 +2400")

Given a file "sys.log" containing "Mar 30 09:14:02 desk1 cron: done\n"
When read_log(path) is called
Then its one record has "time" "Mar 30 09:14:02" and no key "time_text"
```
