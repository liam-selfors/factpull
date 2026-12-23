# AC-BUILD-022

Covers: R-BUILD-005
Kind: generated-test

```gherkin
Given a workspace w made with factpull.toml defaults (a model provider that is not "none"),
  FACTPULL_CLAUDE naming a script in tmp_path that appends a line to a log file and exits 1,
  the fake dmt, a template with main.people (id INTEGER, name VARCHAR), main.firms (firm_id INTEGER,
  company VARCHAR), main.party and
  main.party_member as in AC-BUILD-016, and two sources:
  people.csv ("id,name\n1,Ada\n2,Bo\n3,Jon Smith\n4,John Smith\n") and
  firms.csv ("firm_id,company\n1,ACME Corporation\n2,Acme Corp\n3,Globex Ltd\n")
When main(["build", "--workspace", w]) is called
Then it returns 0, the script's log file does not exist, the party table holds one "organization"
  row with members 2, and "Jon Smith" and "John Smith" are in two different parties
```
