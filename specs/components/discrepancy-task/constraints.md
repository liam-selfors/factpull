# Discrepancy Task — Non-Functional Constraints

- **Standard library**, plus `duckdb`, besides its dependencies.
- The database is opened read-only; the only file written is the ledger's `audit.jsonl`, through `fact-ledger` `append`.
- **Scale.** Listing 10,000 discrepancies with 50,000 observations completes in under 5 seconds.
