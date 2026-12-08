# R-CFG-001

**R-CFG-001** — `load_config(workspace)` MUST read `<workspace>/factpull.toml` and return a `Config` in which every absent table or key has the default the interface states and every relative path is resolved against the absolute workspace path. When the file does not exist it MUST raise `ConfigError` with a message starting `factpull.toml: ` and containing `not found`; when it is not valid TOML, a message starting `factpull.toml: ` and containing `invalid TOML`.
