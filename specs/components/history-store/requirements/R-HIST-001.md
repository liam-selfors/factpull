# R-HIST-001

**R-HIST-001** — `check` MUST read the history without changing it and return its format and build count, `None` when there is none, and raise `HistoryError` with the interface's messages for a history it cannot read, one without `history_meta`, `build_log` or a format, and one whose format is newer than `FORMAT`; `history_path` MUST name the file as the interface states.
