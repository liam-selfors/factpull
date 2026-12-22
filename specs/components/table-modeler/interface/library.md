# Library

Implements: `specs/architecture/dependency-loading.md`

One module file, `table_modeler.py`.

```
build_model(profiles: list[TableProfile], inclusions: list[Inclusion], *, repo_root: str = ".") -> LogicalModel
surrogate_key_name(entity: str, *, repo_root: str = ".") -> str
```

`TableProfile` and `Inclusion` are `table-profiler`'s; `LogicalModel`,
`EntityType`, `Field` and `Relationship` are `fp-records`', all reached
through dependency loading with `repo_root`.

## Mapping

- Entity types appear in the order of `profiles`, one per profile, named
  as the profile. `description` is `Rows of <file name>.`, the file name
  being the part of `source_id` after its last `/` or `\` (`Rows of
  ext.csv.` for `/Users/me/work/outside/ext.csv`), so the model, the
  database's comments and the exports name no folder of the machine that
  built them; the full source id stays in `source_ids` and in
  provenance. `source_ids` is `[<source_id>]`.
- Fields appear in the profile's column order, one per column: `name`
  and `type` as profiled; `nullable` is the column's `nullable`, except
  `False` for a primary key column; `description` is
  `From column "<source_name>".`; `accepted_values` `None`.
- `primary_key` is the profile's `primary_key`. When that is empty, a
  field named `surrogate_key_name(entity)` (`table-profiler`
  `shorten_name("<entity>_key")`, or `shorten_name` of `<entity>_key_2`,
  `_3`, … when a column already has that name) of type
  `bigint`, not nullable, description `Row number in the source, from 1.`,
  is inserted first, and it is the primary key.
- Relationships appear in the order of `inclusions`, one per inclusion
  whose two tables both have entity types: `name` `<from_table>_<from_column>`,
  `from_entity` and `to_entity` the table names, `from_fields`
  `[from_column]`, `to_fields` `[to_column]`, and `nullable` the from
  field's `nullable`.

## Dependency loading

Each dependency is loaded by file path every time a function needs it,
never by a bare `import` and never cached outside `sys.modules`. The
file is `<repo_root>/gen/<slug>/<module>.py` when `<repo_root>/gen/<slug>/`
exists, otherwise the same path under the tool root: the parent of the
`gen` directory that holds this component's own module file. When
`sys.modules[<module>]` already holds a module whose `__file__` resolves
to that same file, it is used as is; otherwise the file is executed and
the new module is stored as `sys.modules[<module>]`.
