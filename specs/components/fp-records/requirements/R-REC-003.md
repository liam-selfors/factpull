# R-REC-003

**R-REC-003** — `write_facts(facts, path)` MUST write one JSON object per line (JSON Lines, UTF-8, `\n` endings) in the order given, creating parent directories, and `read_facts(path)` MUST return the facts in file order, skipping blank lines.
