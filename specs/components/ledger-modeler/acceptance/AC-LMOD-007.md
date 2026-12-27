# AC-LMOD-007

Covers: R-LMOD-005
Kind: generated-test

```gherkin
Given a ledger (types.SimpleNamespace) with run r1 (as in AC-LMOD-001) and observations
    ob (run r1, claim_key "a|x", claim_id "c1", stated_value "10000", correction_id "x1"): attribute contract "Alder"
      attribute "value" value "1000", location 0-5, quote "The Alder contract is 10,000.", confidence 0.9;
    om (run r1, claim_key "a|y", entered_by "person:liam", correction_id "x3"): attribute contract "Alder" attribute
      "phase_two_value" value "1500", location None, quote "and 1,500 for phase two", confidence 1.0
  and a detection (types.SimpleNamespace) whose claims are "a|x" (entered 0) and "a|y" (entered 1), with no values or
  discrepancies
When model_ledger(ledger, detection) is called
Then the observation rows' value, stated_value, correction_id and entered_by cells are "1000", "10000", "x1", None for
  ob and "1500", None, "x3", "person:liam" for om
And om's location cell is "entered by person:liam"
And the claim rows' entered cells are "0" and "1"
```
