# R-LOAD-002

**R-LOAD-002** — `load` MUST, in one transaction, replace each batch's entity rows with the batch's converted rows and replace the provenance table's rows with every batch's provenance rows, creating `factpull_provenance` with the interface's columns when it does not exist, whatever foreign keys the tables have between them, and return the row counts per entity and for `factpull_provenance`.
