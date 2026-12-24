# AC-DISC2-012

Covers: R-DISC2-005
Kind: generated-test

```gherkin
Given a Ledger (fact-ledger) with one run per source, all pass 1, model "m", prompt_version "p", started_at
    "2026-12-20T10:00:00Z": r1 for "s" (hash "h1"), r2 for "t" (hash "h2"), r3 for "u" (hash "h3"),
    r4 for "m" (hash "h4") and r5 for "d" (hash "h5"),
  and observations (claim_key from fact-ledger claim_key unless stated; evidence quote "q", confidence 0.9,
    location {"start": <start>} with the start given, else no location):
    o1 (r1, start 100) and o2 (r1, start 900): attribute decision "Budget" attribute "amount", values "$4MM" and "$5MM";
    o3 (r2): attribute decision "Raptor approval" attribute "date" value "2000-05";
    o4 (r3): attribute decision "Raptor approval" attribute "date" value "May 2000";
    o5 (r4, start 50): attribute decision "Advanced chip" attribute "chip" value "advanced chip", claim_key "K";
    o6 (r4, start 400): relationship decision "Regular chip" relation "supersedes" target decision "Advanced chip";
    o7 (r5): attribute decision "Chip" attribute "chip" value "regular chip", claim_key "K"
  and no events, and current {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}
When detect(ledger, current, now="2026-12-20T11:00:00Z") is called
Then no discrepancy has kind value_conflict
And the claim of "Budget" has current_value "$5mm" and gives a ("superseded", "accepted") discrepancy with values
  ["$4mm", "$5mm"] and suggested_check "amount was given as $5mm, after $4mm. Confirm the earlier value no longer holds."
And the claim "Raptor approval" has current_value "2000-05" and its only ClaimValue has value "2000-05" and observations 2
And claim "K" has current_value "regular chip" and gives a ("superseded", "accepted") discrepancy with values
  ["advanced chip", "regular chip"] and suggested_check
  "chip was given as regular chip, after advanced chip. Confirm the earlier value no longer holds."
And the relationship claim of "Regular chip" gives a ("superseded", "accepted") discrepancy

Given the same ledger without o6
When detect is called
Then claim "K" gives a ("value_conflict", "open") discrepancy with values ["advanced chip", "regular chip"]
  and current_value "advanced chip" (a tie between the two runs goes to the smaller value)

Given the same ledger, and contradictions [["K", <the entity claim key of decision "Chip">],
  [<the entity claim key of decision "Advanced chip">, <the entity claim key of decision "Chip">]]
  where o7 is preceded by an entity observation o8 (r5) of decision "Chip" and o5 by an entity observation o9 (r4) of decision "Advanced chip"
When detect is called with those contradictions
Then no discrepancy has kind contradiction (both pairs have a side whose subject entity "Advanced chip" is retired)
```
