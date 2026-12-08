# Source Discovery — Non-Functional Constraints

- **Standard library only**, plus `fp-records` through dependency loading.
- **Streaming hash.** Files are hashed in blocks of at most 1 MiB, so a
  file larger than memory can be hashed.
- **Scale.** Discovering 10,000 small files completes in under 10 seconds.
