# dmt Writer — Non-Functional Constraints

- **Standard library**, plus `PyYAML`.
- **Deterministic.** Equal inputs write byte-identical files.
- **No secrets on disk.** A PostgreSQL password is never written to any
  file.
- **No text is code.** Nothing in a name, description, accepted value,
  path or connection setting is ever evaluated by dmt.
