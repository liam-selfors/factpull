# Log Reader — Non-Functional Constraints

- **Standard library only.**
- **Streaming.** The file is read line by line; only the records are
  kept in memory.
- **Scale.** Reading a 100 MB log of 1,000,000 lines completes in under
  60 seconds.
