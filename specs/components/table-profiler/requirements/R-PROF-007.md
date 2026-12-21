# R-PROF-007

**R-PROF-007** — When tables from several sources could be a column's parent, `find_relationships` MUST consider only those from the column's own source, if any, before applying the name rule, so a nested table links to its parent in the same file even when another file gave tables of the same full name.
