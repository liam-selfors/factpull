# AC-PARTY-001

Covers: R-PARTY-001
Kind: generated-test

```gherkin
Given the module party_resolver
When person_key is called with "Hall Jr., Robert L.", "Kitchen, Louise", "John J. Llodra", "O'Neil-Smith, Mary", "Craig" and None
Then it returns "robert hall", "louise kitchen", "john llodra", "mary o'neil-smith", "craig" and ""

When org_key is called with "The Acme Co. Inc", "Enron Corp.", "Central Maine Power Company", "Co" and None
Then it returns "acme", "enron", "central maine power", "" and ""

When column_roles(["Full Name", "email_opt_in", "Email Address", "Org"],
  [["Ann Lee", "yes", "ann@x.com", "Acme"], ["Bo Chen", "no", "", "Beta"]]) is called
Then it returns {"email": 2, "name": 0, "first": None, "last": None, "org": 3, "people": []}

When column_roles(["First Name", "Last Name", "counterparty"], [["Ann", "Lee", "X"]]) is called
Then it returns {"email": None, "name": None, "first": 0, "last": 1, "org": 2, "people": []}

When column_roles(["first_name", "surname", "e_mail"], [["Ann", "Lee", "a@x"]]) is called
Then it returns {"email": None, "name": None, "first": None, "last": None, "org": None, "people": []}

When column_roles(["deal", "Originator", "owner", "approved_by", "name"], [["CMP", "Ader, Jeff", "x@y", None, "Ann"]]) is called
Then it returns {"email": None, "name": 4, "first": None, "last": None, "org": None, "people": [1, 2, 3]}
```
