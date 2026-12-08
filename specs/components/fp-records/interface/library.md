# Library

One module file, `fp_records.py`.

```
to_dict(obj: Source | Location | Chunk | Evidence | Fact | Field | Relationship | EntityType | LogicalModel) -> dict
source_from_dict(d: dict) -> Source
chunk_from_dict(d: dict) -> Chunk
fact_from_dict(d: dict) -> Fact
model_from_dict(d: dict) -> LogicalModel
fact_id(f: Fact) -> str
write_facts(facts: list[Fact], path: str) -> None
read_facts(path: str) -> list[Fact]
class RecordFormatError(ValueError)
```

Every type in `interface/data/` is a mutable dataclass (`eq=True`) with
the fields of its document, in that order, built by keyword. List fields
default to new empty lists, dict fields to new empty dicts, `Evidence.confidence`
to `1.0`, `Field.nullable` to true, and every other optional field to `None`.

`RecordFormatError` is raised by every `*_from_dict` function and by
`read_facts`; its message names the missing or wrongly typed key, and for
`read_facts` the 1-based line number.
