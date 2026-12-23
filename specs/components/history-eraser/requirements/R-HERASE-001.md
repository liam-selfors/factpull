# R-HERASE-001

**R-HERASE-001** — `match_name` and `erase` MUST behave as the interface states: whole-word, case-insensitive matching after NFC normalization; without `apply` nothing is changed; with `apply` every version of each chosen key leaves the history, a DuckDB history is written afresh and swapped in only after the checks pass, leaving no erased value in its bytes and no `.tmp` or `.wal` file, PostgreSQL tables are vacuumed, and `erase_log` gets counts only.
