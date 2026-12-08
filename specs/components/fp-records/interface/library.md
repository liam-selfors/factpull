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

Required fields (a `*_from_dict` input without one raises
`RecordFormatError` naming the key; every other key may be absent and takes
its default): `Source.source_id`, `kind`, `content_hash`; `Location` none;
`Chunk.source_id`, `index`, `start`, `end`, `text`; `Evidence.source_id`,
`location`, `quote`; `Fact.kind`, `entity_type`, `entity_name`, `evidence`;
`Field.name`, `type`; `EntityType.name`; `Relationship.name`, `from_entity`,
`from_fields`, `to_entity`, `to_fields`; `LogicalModel` none.

`RecordFormatError` is raised by every `*_from_dict` function and by
`read_facts`; its message names the missing or wrongly typed key, and for
`read_facts` the 1-based line number.

## Key order

`to_dict(x)` returns a dict whose keys, at every level of nesting, are in
the order of the data document, which is also the dataclass field order.

## Facts file format

A facts file is UTF-8 JSON Lines with no header: one line per fact, in list
order, each line being `json.dumps(to_dict(fact), ensure_ascii=False)` (the
default separators `", "` and `": "`) followed by `\n`. The file ends with
`\n` after the last fact; an empty list writes an empty file. Blank or
whitespace-only lines are ignored when reading. `read_facts` parses each
other line with `json.loads` and builds it with `fact_from_dict`, so for any
list of valid facts, `read_facts(p) == facts` after `write_facts(facts, p)`,
with nested `Evidence` and `Location` rebuilt as dataclasses.

## Validation order

`*_from_dict` checks keys in the order of the data document and raises on
the first problem it finds, so its message names that key. A nested object
(`evidence`, `location`, a field, a relationship, an entity type) is checked
as a whole before the next key of its parent.
