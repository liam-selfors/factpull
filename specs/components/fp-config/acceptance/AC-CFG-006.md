# AC-CFG-006

Covers: R-CFG-003
Kind: generated-test

```gherkin
Given a factpull.toml with two connections both named "crm", urls "duckdb:///a.duckdb" and "sqlite:///b.db"
When load_config is called
Then it raises ConfigError whose message starts "connections[1].name: "

Given a factpull.toml with one connection named "CRM" and url "duckdb:///a.duckdb"
When load_config is called
Then it raises ConfigError whose message starts "connections[0].name: "

Given a factpull.toml with one connection named "crm" and url "mysql://h/db"
When load_config is called
Then it raises ConfigError whose message starts "connections[0].url: "
```
