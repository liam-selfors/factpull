# AC-PROF-013

Covers: R-PROF-007
Kind: generated-test

```gherkin
Given a1 = profile_table("orders.items", "a/orders.json", ["orders.items_id", "sku"], [["1", "x"], ["2", "y"]]),
  t1 = profile_table("orders.items.tags", "a/orders.json", ["orders.items.tags_id", "orders.items_id", "value"],
  [["1", "1", "p"], ["2", "2", "q"]]),
  a2 = profile_table("orders.items", "b/orders.json", ["orders.items_id", "sku"], [["1", "z"], ["2", "w"]])
  with a2.name then set to "orders_items_2",
  and t2 = profile_table("orders.items.tags", "b/orders.json", ["orders.items.tags_id", "orders.items_id", "value"],
  [["1", "2", "r"]]) with t2.name then set to "orders_items_tags_2"
When find_relationships([a1, t1, a2, t2], rows_by_table) is called, with each profile's rows under its name
Then the inclusion from "orders_items_tags" column "orders_items_id" goes to "orders_items",
  and the inclusion from "orders_items_tags_2" column "orders_items_id" goes to "orders_items_2"

Given c = profile_table("customers", "customers.csv", ["customer_id", "name"], [["1", "Ada"], ["2", "Bo"]]),
  o = profile_table("shop", "shop.json", ["shop_id", "customer_id"], [["1", "1"], ["2", "2"], ["3", "1"]])
  and i = profile_table("shop.items", "shop.json", ["shop.items_id", "shop_id", "sku"], [["1", "1", "x"], ["2", "2", "y"]])
When find_relationships([c, o, i], rows_by_table) is called, with each profile's rows under its name
Then the inclusion from "shop" column "customer_id" goes to "customers",
  and the inclusion from "shop_items" column "shop_id" goes to "shop"
```
