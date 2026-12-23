# AC-TING-002

Covers: R-TING-002
Kind: generated-test

*Entity types for* a TableSet: per profile, an fp-records `EntityType` named as the profile,
with a leading `Field` `<name>_key` of type `bigint` when the profile's `primary_key` is empty,
then one `Field` per column of type `string`, and `primary_key` the profile's `primary_key`, or
`["<name>_key"]` when that is empty.

```gherkin
Given events.csv ("what,who\n\nopen,Ada\nclose,\n") as a Source of kind "table" with source_id
  "sources/events.csv", tables = read_tables([it]), and the entity types for tables
When table_batches(<those entity types>, tables) is called
Then it returns one RowBatch with entity "events", columns ["events_key", "what", "who"],
  types ["bigint", "string", "string"] and rows [["1", "open", "Ada"], ["2", "close", None]],
  its provenance is a generator, and listing it gives exactly 3 ProvenanceRows, in this order:
  ("events", "1", "what", "sources/events.csv", "line 3, column what", "open", 1.0),
  ("events", "1", "who", "sources/events.csv", "line 3, column who", "Ada", 1.0),
  ("events", "2", "what", "sources/events.csv", "line 4, column what", "close", 1.0)
```
