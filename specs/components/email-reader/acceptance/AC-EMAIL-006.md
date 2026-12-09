# AC-EMAIL-006

Covers: R-EMAIL-003
Kind: generated-test

```gherkin
Given a body "Awesome\n--------------------------\nJeff Golden\nSent By Mark"
When clean_body is called on it
Then it returns "Awesome"

Given a body "Will do.\n\n -----Original Message-----\nFrom: \tKitchen, Louise\nSent:\tMonday"
When clean_body is called on it
Then it returns "Will do."

Given a body "Sounds better.\n\nFred Sampaio\n05/26/2001 10:51 AM\n  To:\tRemi\ncc:\tOrlando"
When clean_body is called on it
Then it returns "Sounds better."
```
