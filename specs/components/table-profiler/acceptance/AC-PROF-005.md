# AC-PROF-005

Covers: R-PROF-004
Kind: generated-test

```gherkin
Given profiles made by profile_table for
  "customers" (columns customer_id, name; rows [["1","Ada"],["2","Bob"]]),
  "orders" (columns order_id, customer_id, total; rows [["10","1","5"],["11","2","7"],["12","1","1"]]),
  "products" (columns product_id; rows [["1"],["2"],["5"]])
  and rows_by_table holding the same rows under "customers", "orders" and "products"
When find_relationships(profiles, rows_by_table) is called
Then it returns exactly [Inclusion(from_table="orders", from_column="customer_id",
  to_table="customers", to_column="customer_id")]
  (orders.total's values {"5","7","1"} are not all in customers or products keys
   except products.product_id, which they are not, since "7" is missing)
```
