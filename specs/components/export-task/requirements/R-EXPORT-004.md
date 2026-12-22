# R-EXPORT-004

**R-EXPORT-004** — `main` MUST change only Factpull's own files when it exports dbt, as the interface's "dbt files" section states: refuse, changing nothing, when a file it would write exists and is not Factpull's; remove the files it wrote last time and no longer writes, unless a person changed them; delete nothing in the default folder while it has no manifest; and record what it wrote in the manifest.
