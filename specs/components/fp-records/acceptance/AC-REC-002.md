# AC-REC-002

Covers: R-REC-001
Kind: generated-test

```gherkin
Given a LogicalModel with entity types "customer" (primary key
  ["customer_id"], fields customer_id bigint not null and email
  string(320)) and "orders", and one Relationship "orders_customer" from
  orders.customer_id to customer.customer_id
When model_from_dict(to_dict(m)) is called
Then the result equals m and its relationships[0] is a Relationship instance
```
