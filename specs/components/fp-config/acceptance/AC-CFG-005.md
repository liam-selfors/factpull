# AC-CFG-005

Covers: R-CFG-003
Kind: generated-test

```gherkin
Given a factpull.toml with one connection name "crm" and url
  "postgresql://app:${CRM_PW}@db/crm", and environ {"CRM_PW": "s3"}
When load_config(w, environ) is called
Then connections[0].url is "postgresql://app:s3@db/crm" and its schemas is []

Given the same file and environ {}
When load_config(w, environ) is called
Then it raises ConfigError whose message starts "connections[0].url: " and contains "CRM_PW"
```
