# `LogicalModel`, `EntityType`, `Field`, `Relationship`

```json
{"entity_types": [
  {"name": "customer", "description": "A customer.", "primary_key": ["customer_id"],
   "fields": [{"name": "customer_id", "type": "bigint", "nullable": false, "description": "", "accepted_values": null},
              {"name": "email", "type": "string(320)", "nullable": true, "description": "", "accepted_values": null}],
   "source_ids": ["sources/customers.csv"]}],
 "relationships": [
  {"name": "orders_customer", "from_entity": "orders", "from_fields": ["customer_id"],
   "to_entity": "customer", "to_fields": ["customer_id"], "nullable": false}]}
```

`type` is a logical type (glossary). Entity and field names are lower
snake_case. `accepted_values` is `null` or a list of strings.
