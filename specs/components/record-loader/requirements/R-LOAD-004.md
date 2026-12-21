# R-LOAD-004

**R-LOAD-004** — For `duckdb`, `load` MUST insert rows through the temporary CSV file and `COPY` the interface's "Loading" section states, so that every cell, including `None`, the empty string, double quotes, commas and line breaks, reads back from the table exactly as converted, and MUST leave no temporary file behind.
