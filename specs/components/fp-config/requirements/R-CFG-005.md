# R-CFG-005

**R-CFG-005** — `default_config_text()` MUST return TOML text that `load_config` reads to exactly the defaults (no connections). It MUST contain the tables `[sources]`, `[model]`, `[extract]` and `[output]`, in that order, each header on its own line written exactly as `[<table>]` and immediately preceded (no blank line between) by a line starting with `#`, and each with every key of that table set to its default. It MUST NOT contain an active `[[connections]]` table; an example may appear only in comment lines.
