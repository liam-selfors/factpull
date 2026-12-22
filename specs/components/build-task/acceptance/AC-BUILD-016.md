# AC-BUILD-016

Covers: R-BUILD-005
Kind: generated-test

```gherkin
Given a workspace w whose config sets the model provider to "none", the fake dmt, a template with
  main.customers (customer_id INTEGER, company VARCHAR), main.accounts (account_id INTEGER, company_name VARCHAR),
  main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, email VARCHAR, members BIGINT) and
  main.party_member (member_kind VARCHAR, member_ref VARCHAR, party_id VARCHAR, source_id VARCHAR, name VARCHAR,
  email VARCHAR), and two sources:
  customers.csv ("customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n") and
  accounts.csv ("account_id,company_name\n10,Acme Corp\n11,Initech\n")
When main(["build", "--workspace", w]) is called
Then it returns 0, the model written to <w>/model has entity types customers, accounts, party
  and party_member, in that order, the party table holds exactly one "organization" row with
  members "2" whose party_member rows have source_ids "sources/accounts.csv" and
  "sources/customers.csv", and no model call was made

Given a workspace whose config sets the model provider to "none", the fake dmt, a template with main.t (id INTEGER),
  and only t.csv ("id\n1\n")
When main(["build", "--workspace", w]) is called
Then it returns 0 and the model written to <w>/model has the one entity type t
```
