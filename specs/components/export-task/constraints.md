# Export Task — Non-Functional Constraints

- **Standard library only**, plus `fp-config` and `dmt-runner` through
  dependency loading.
- **dmt only through its CLI** (D1): no dmt module is imported.
- **No database connection.** The export reads only the dmt project.
