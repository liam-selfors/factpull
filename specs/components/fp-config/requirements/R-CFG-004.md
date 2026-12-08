# R-CFG-004

**R-CFG-004** — `find_workspace(start)` MUST return the absolute path of the nearest directory, starting at `start` and moving to each parent in turn, that contains a file named `factpull.toml`, and MUST raise `ConfigError` with a message starting `factpull.toml: ` and containing `no workspace` when the filesystem root is reached without finding one.
