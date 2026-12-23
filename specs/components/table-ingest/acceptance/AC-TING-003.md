# AC-TING-003

Covers: R-TING-002
Kind: generated-test

*Entity types for* a TableSet: per profile, an fp-records `EntityType` named as the profile,
with a leading `Field` `<name>_key` of type `bigint` when the profile's `primary_key` is empty,
then one `Field` per column of type `string`, and `primary_key` the profile's `primary_key`, or
`["<name>_key"]` when that is empty.

```gherkin
Given orders.json ("{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}")
  as a Source of kind "tree" with source_id "sources/orders.json", tables = read_tables([it]),
  and the entity types for tables
When table_batches(<the entity types for tables>, tables) is called
Then the batch of entity "orders_items" has a ProvenanceRow with entity_key "2", field "sku",
  location "pointer /data/0/items/1/sku" and quote "B2"

Given three.json ("{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}") read and modeled the same way
When table_batches is called
Then the batch of entity "three" has a ProvenanceRow with field "three_id" and location "document root",
  one with field "title" and location "pointer /title", and no batch has a row whose location is "pointer "
```
