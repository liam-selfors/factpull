# Claim Identity — Non-Functional Constraints

- **Standard library only**, plus `fact-ledger` through dependency loading.
- **No model call, no network, no database.** It reads the ledger it is given and its own registry file.
- **Append-only.** It never rewrites a registry line; the only change other than appending is removing a last line that was cut off, and the records of an incomplete last run, and `remove`, which drops whole records for `factpull erase`.
- **Scale.** Assigning IDs to a ledger of 20,000 observations from 200 runs of one source, none registered, completes in under 30 seconds.
