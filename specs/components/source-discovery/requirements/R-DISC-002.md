# R-DISC-002

**R-DISC-002** — `discover` MUST return one `Source` per regular file found under each of `paths` (a file path is taken as itself; a directory is walked recursively) whose kind `detect_kind` recognizes, skipping any file or directory whose name starts with `.` and any file whose source id matches an `exclude` pattern, with no duplicates when paths overlap, sorted by source id. Each `Source` has the source id the interface defines, the detected kind and media type, the absolute `path`, the lowercase hex SHA-256 of the file's bytes as `content_hash`, and `meta` `{}`.
