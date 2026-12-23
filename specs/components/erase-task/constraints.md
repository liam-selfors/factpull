# Erase Task — Non-Functional Constraints

- **Standard library**, plus `duckdb`; its dependencies through dependency loading. No model call and no network.
- **Preview changes nothing.** Without `--yes`, no file in the workspace or the history changes.
- **Safe to run again.** Each step leaves its store either as it was or erased; running the same `erase --yes` again after any interruption finishes the job and ends in the same files as one uninterrupted run.
- **Logs counts only.** Nothing it writes holds the key, the name or a removed value.
