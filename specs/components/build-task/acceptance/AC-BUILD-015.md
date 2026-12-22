# AC-BUILD-015

Covers: R-BUILD-004
Kind: generated-test

```gherkin
Given a workspace w whose config sets the model provider to "none", the fake dmt, and two sources:
  customers.csv ("customer_id,company\n1,ACME Corporation\n2,Globex Ltd\n") and
  accounts.csv ("account_id,company_name\n10,Acme Corp\n11,Initech\n")
When main(["build", "--workspace", w]) is called
Then it returns 0, the model written to <w>/model has entity types customers, accounts, party
  and party_member, in that order, the party table holds exactly one "organization" row with
  members "2" whose party_member rows have source_ids "sources/accounts.csv" and
  "sources/customers.csv", and no model call was made
```
