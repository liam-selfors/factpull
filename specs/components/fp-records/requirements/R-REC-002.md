# R-REC-002

**R-REC-002** — `fact_id(f)` MUST return the first 16 lowercase hex characters of the SHA-256 of the JSON text of `to_dict(f)` with its `evidence.confidence` removed, serialized with sorted keys and no whitespace, so two facts that differ only in confidence share an id. `fact_id` MUST NOT modify `f` or any object reachable from it: the confidence is removed from a fresh `to_dict(f)` result.
