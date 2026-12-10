# Claim Matcher — Non-Functional Constraints

- **Standard library only**, besides its dependencies.
- **Deterministic** given the same ledger, `current` and model replies; the input ledger is not changed.
- **Only `llm-client` calls a model**, and only when `model` is not `None` and there are at least two attribute claims to compare.
