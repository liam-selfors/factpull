# R-HIST-003

**R-HIST-003** — `record` MUST write a version only for a row whose key is new or whose hash changed, a tombstone for each key no longer present (and for every open key of a removed table), skip a table whose fingerprint and key are unchanged, keep `row_state` and `table_state` as the last recorded state, and write one `build_log` row per call.
