# Fact Ledger — Non-Functional Constraints

- **Standard library only.**
- **Append-only.** No function rewrites or truncates a ledger file.
- **Scale.** Reading a ledger of 200,000 observations completes in under 10 seconds.
