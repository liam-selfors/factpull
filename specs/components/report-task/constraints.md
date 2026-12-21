# Report Task — Non-Functional Constraints

- **Standard library**, plus `duckdb`, besides its dependencies.
- The database is opened read-only and the ledger is only read; the verbs write no file.
- **Scale.** Either verb over 20,000 claims with 100,000 observations and 50,000 messages completes in under 5 seconds.
