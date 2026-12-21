# R-EXPORT-002

**R-EXPORT-002** — `main` MUST run the interface's "Steps" in order: find the workspace and project, choose the output path (default or `--out` made absolute), run the stated dmt command in the project directory, and print `Wrote <path>` and return 0 when dmt succeeds.
