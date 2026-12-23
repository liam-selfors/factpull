# AC-BUILD-010

Covers: R-BUILD-002
Kind: generated-test

```gherkin
Given a workspace whose only source is orders.json
  ("{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"),
  a fake dmt, and a DuckDB file in which the test has created main.orders (id INTEGER, customer VARCHAR)
  and main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)
When main(["build", "--workspace", w]) is called
Then it returns 0, stdout's first line is
  "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds",
  model/models/factpull.yml declares entities orders and orders_items with a foreign key
  on orders_items referencing ref('orders'), main.orders holds exactly (7, 'Acme'),
  main.orders_items holds exactly (1, 7, 'A1') and (2, 7, 'B2'), and main.factpull_provenance
  has a row with entity "orders_items", entity_key "2", field "sku", source_id "sources/orders.json",
  location "pointer /data/0/items/1/sku", quote "B2" and confidence 1.0

Given a workspace whose only source is three.json ("{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}"),
  a fake dmt, and a DuckDB file in which the test has created main.three (three_id INTEGER, title VARCHAR)
  and main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)
When main(["build", "--workspace", w]) is called
Then it returns 0, and main.factpull_provenance has a row with entity "three", entity_key "1", field
  "three_id" and location "document root", a row with entity "three", field "title" and location
  "pointer /title", and no row whose location is "pointer "
```
