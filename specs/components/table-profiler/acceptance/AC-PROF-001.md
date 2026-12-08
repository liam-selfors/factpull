# AC-PROF-001

Covers: R-PROF-001
Kind: generated-test

```gherkin
Given the inputs ("Order ID", 1), ("OrderID", 2), ("  Café Name ", 3),
  ("2024 Total ($)", 4), ("***", 5), ("customer-email", 6)
When normalize_name is called on each
Then it returns "order_id", "order_id", "cafe_name", "c_2024_total",
  "column_5" and "customer_email"
```
