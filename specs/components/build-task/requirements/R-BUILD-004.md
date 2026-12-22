# R-BUILD-004

**R-BUILD-004** — For `postgres`, `main` MUST empty Factpull's tables before `apply` exactly when the interface's step 7a says the plan needs it, remove `build.json` first, say so on stdout, and say on stderr that the tables are empty when the build fails after that; in every other build, except one that step 7r empties (R-BUILD-007), it MUST NOT touch a row outside `load`.
