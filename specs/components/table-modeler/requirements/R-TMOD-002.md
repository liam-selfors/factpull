# R-TMOD-002

**R-TMOD-002** — For a profile with an empty `primary_key`, `build_model` MUST insert the surrogate key field the interface's "Mapping" section describes as the entity's first field and make it the primary key; `surrogate_key_name(entity)` MUST return `table-profiler` `shorten_name("<entity>_key")`.
