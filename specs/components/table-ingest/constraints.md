# Table Ingest — Non-Functional Constraints

- **Standard library only**, plus its dependencies through dependency loading.
- **Memory.** Provenance is made lazily, so a batch never holds one object per cell.
- **No database, no model call, no output.** It reads only the source files it is given.
