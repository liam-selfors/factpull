# Corrections Task — Non-Functional Constraints

- **Standard library only**, besides its dependencies.
- **Never overwrites a file.** `export` creates its file or stops; `apply` only reads the sheet.
- **Scale.** Exporting 50,000 statements, and applying a sheet of 50,000 rows of which 1,000 are filled in, each complete in under 10 seconds, not counting `discrepancy-task`.
