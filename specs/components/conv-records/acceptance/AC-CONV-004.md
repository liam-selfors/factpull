# AC-CONV-004

Covers: R-CONV-004
Kind: generated-test

```gherkin
Given messages whose sent_at are None, "2025-03-02T08:00:00Z", "2025-03-01T23:59:59Z" and None
When started_at(messages) is called
Then it returns "2025-03-01T23:59:59Z"

When started_at is called with messages whose sent_at are all None, or with []
Then it returns None
```
