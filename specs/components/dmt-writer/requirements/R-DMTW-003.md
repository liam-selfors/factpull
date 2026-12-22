# R-DMTW-003

**R-DMTW-003** — `write_project` MUST write `dmt_project.yml`, `profiles.yml` and `models/factpull.yml` with the content and serialization the interface's "Files" section states, so that `profiles.yml` rendered with Jinja and then parsed as YAML yields the exact password, delete any other `factpull*.yml` in `models/` first, and return the three absolute paths in that order.
