# AC-TING-004

Covers: R-TING-002
Kind: generated-test

*Entity types for* a TableSet: per profile, an fp-records `EntityType` named as the profile,
with a leading `Field` `<name>_key` of type `bigint` when the profile's `primary_key` is empty,
then one `Field` per column of type `string`, and `primary_key` the profile's `primary_key`, or
`["<name>_key"]` when that is empty.

```gherkin
Given desk.log ("2001-03-30 09:14:02,250 INFO deal D-101 approved\n2001-03-30 09:14:03 ERROR pricing failed\n  at quote()\n")
  as a Source of kind "log" with source_id "sources/desk.log", tables = read_tables([it]),
  and the entity types for tables
When table_batches(<the entity types for tables>, tables) is called
Then the batch of entity "desk" has 2 rows, and its provenance has a row with entity_key "2",
  field "message", location "line 2, field message" and quote "pricing failed\n  at quote()",
  and a row with entity_key "1", field "time", location "line 1, field time" and
  quote "2001-03-30 09:14:02,250"
```
