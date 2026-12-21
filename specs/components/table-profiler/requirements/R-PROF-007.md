# R-PROF-007

**R-PROF-007** — When tables from several sources could be a column's parent, `find_relationships` MUST apply the name rule first and use the column's own source only to choose among several name matches, so a nested table links to its parent in the same file when another file gave tables of the same full name, and a column named after a table in another file still links to that table.
