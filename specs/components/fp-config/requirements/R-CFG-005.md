# R-CFG-005

**R-CFG-005** — `default_config_text()` MUST return TOML text, with a comment line before each table, that `load_config` reads to exactly the defaults (no connections), so a workspace initialised with it equals one with an empty `factpull.toml`.
