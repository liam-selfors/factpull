# Cross Checker — Non-Functional Constraints

- **Standard library only**, besides its dependencies.
- **Deterministic** given the same input and model replies.
- **Only `llm-client` calls a model**, and only when `model` is not `None` and there is at least one candidate.
