# AC-TMOD-003

Covers: R-TMOD-003
Kind: generated-test

```gherkin
Given profiles from profile_table for "customers" (columns customer_id; rows [["1"],["2"]])
  and "orders" (columns order_id, customer_id; rows [["10","1"],["11",None]]),
  and inclusions [Inclusion("orders","customer_id","customers","customer_id"),
  Inclusion("orders","customer_id","ghosts","ghost_id")]
When build_model(profiles, inclusions) is called
Then relationships is exactly [Relationship(name="orders_customer_id", from_entity="orders",
  from_fields=["customer_id"], to_entity="customers", to_fields=["customer_id"], nullable=True)]
```
