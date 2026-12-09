# Conversation Pipeline — Non-Functional Constraints

- **Standard library only**, besides its dependencies.
- **Only `fact-extractor` (through `llm-client`) calls a model.** Tests pass a stub `call`.
