# R-LOG-004

**R-LOG-004** — `read_log` MUST write `access` and `leveled` times in ISO 8601 form in `time`, leave invalid times and `syslog` times as written, and return in `written`, per record, the text the line wrote for each field it changed, exactly as the interface's "Times" section states.
