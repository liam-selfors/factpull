# Factpull Records — Non-Functional Constraints

- **Standard library only.**
- **Deterministic JSON.** Keys in the order of the data documents,
  UTF-8, no trailing spaces; `write_facts` writes one fact per line in the
  order given.
- **Scale.** Writing then reading 100,000 facts completes in under 10
  seconds.
