# AC-CID-007

Covers: R-CID-002
Kind: generated-test

```gherkin
Given ledgers (fact-ledger) of entity observations of type "project", all from source "s" (runs r1, r2, r3 in that
    order, each with source_id "s"), claim_key from fact-ledger claim_key,
  and an empty ledger directory for each call (locations as stated, else 0-5)

When assign is called on a ledger with o1 (r1) "alpha budget" and o2 (r2) "alpha budget review plan"
Then o2 gets o1's claim ID (Jaccard 2/4 = 0.5: twice the words still matches)
When assign is called on a ledger with o1 (r1) "alpha budget review plan" and o2 (r2) "alpha budget"
Then o2 gets o1's claim ID
When assign is called on a ledger with o1 (r1) "alpha budget" and o2 (r2) "alpha budget review plan item"
Then o2 gets a new claim ID (Jaccard 2/5 is below 0.5)
When assign is called on a ledger with o1 (r1) "north alpha budget" and o2 (r2) "south alpha budget"
Then o2 gets o1's claim ID (Jaccard 2/4)

Given a ledger with o1 (r1) "alpha budget" at location 0-5, o2 (r2) "alpha budget" at location 10-15 (o2 joins
  o1's ID by key) and o3 (r3) "alpha budget plan" at location 0-15 (it scores the same, 3, against o1 and o2)
When assign is called
Then o3's record has rule "match" and matched "o1" (the first in ledger order among equal scores)
When assign is called again on a new directory with the same ledger
Then o3's record is the same

Given a ledger with p1 (r1) "kiwi", p2 (r1) "mango" and q1 (r2) "kiwi mango" (it scores equally against both IDs)
When assign is called twice on new directories, once with p1 before p2 in the ledger and once with p2 before p1
Then q1 joins the ID of whichever of p1 and p2 comes first in that ledger, both times as the interface's order states
```
