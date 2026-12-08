# AC-DMTW-001

Covers: R-DMTW-001
Kind: generated-test

```gherkin
Given a LogicalModel with entity types
  customers (description "Rows of c.csv.", primary_key ["customer_id"],
    fields customer_id integer not nullable description 'From column "id".',
    and segment string(16) nullable with accepted_values ["a", "b"]) and
  orders (description None, primary_key ["order_id"], fields order_id integer not nullable,
    customer_id integer nullable)
  and one Relationship name "orders_customer_id" from orders [customer_id] to customers [customer_id]
When model_document(model, "main") is called
Then it equals
  {"version": 1, "entities": [
    {"name": "customers", "schema": "main", "description": "Rows of c.csv.",
     "columns": [{"name": "customer_id", "type": "integer", "nullable": False, "description": 'From column "id".'},
                 {"name": "segment", "type": "string(16)", "nullable": True, "description": "", "accepted_values": ["a", "b"]}],
     "primary_key": ["customer_id"]},
    {"name": "orders", "schema": "main", "description": "",
     "columns": [{"name": "order_id", "type": "integer", "nullable": False, "description": ""},
                 {"name": "customer_id", "type": "integer", "nullable": True, "description": ""}],
     "primary_key": ["order_id"],
     "foreign_keys": [{"name": "fk_orders_orders_customer_id", "columns": ["customer_id"],
                       "references": "ref('customers')", "referenced_columns": ["customer_id"]}]}]}
  and list(d["entities"][0]["columns"][1].keys()) is ["name", "type", "nullable", "description", "accepted_values"]
```
