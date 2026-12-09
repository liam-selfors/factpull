# Fact Extractor — Non-Functional Constraints

- **Standard library only**, besides its two dependencies.
- **Only `llm-client` calls the model**; tests pass a stub `call`.
- **Order.** Facts come out in chunk order, then in the order the model
  listed them.
