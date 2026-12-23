# R-LED-003

**R-LED-003** — `remove` MUST rewrite `observations.jsonl` and `audit.jsonl` without the given records, keeping every other line byte for byte and in order, leave `runs.jsonl` untouched, replace each file atomically with no `.tmp` left behind, and change no file when a line cannot be read.
