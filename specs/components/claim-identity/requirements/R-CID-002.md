# R-CID-002

**R-CID-002** — `assign` MUST give every ledger observation a claim ID as the interface's "Assigning" section states: an observation registered before keeps its ID, a later run's claim joins an existing ID only one to one and only with a score of at least `MIN_SCORE`, and the same ledger always gives the same IDs and records.
