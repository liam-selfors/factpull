# R-LMOD-004

**R-LMOD-004** — `model_ledger` MUST keep every wording of a claim joined from differently worded observations, as one `claim_value` row per wording of an entity or relationship claim, and MUST give one `claim_join` row per `match` join with both wordings and both quotes, as the interface's "Rows" section states, so a join never hides a fact.
