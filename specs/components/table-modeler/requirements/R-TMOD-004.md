# R-TMOD-004

**R-TMOD-004** — `build_model` MUST load `fp-records` and `table-profiler` as the interface's "Dependency loading" section states, falling back to the tool root when `repo_root` has no `gen` directory for them, and reusing a module already in `sys.modules` for the same file.
