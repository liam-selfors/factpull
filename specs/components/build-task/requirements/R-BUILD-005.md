# R-BUILD-005

**R-BUILD-005** — `main(["build", ...])` MUST resolve parties across the tables it read when there is no conversation source, as the interface's step 5b states, and MUST NOT call a model for them, whatever the workspace's `[model]` settings.
