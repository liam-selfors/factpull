# AC-LPIPE-008

Covers: R-LPIPE-003
Kind: generated-test

```gherkin
Given the tool root's gen/claim-identity/claim_identity.py loaded as a module and stored as sys.modules["claim_identity"]
  (restored after the test), whose assign is wrapped (monkeypatch) to record each call and then call the original,
  and an empty temporary directory d
When record_and_detect([], {}, ledger_dir=d/"led", model_name=None, now="2026-12-09T11:00:00Z") is called
Then the wrapped assign was called once, and sys.modules["claim_identity"] is still that module

Given instead sys.modules["claim_identity"] set to a types.ModuleType("claim_identity") whose __file__ is
  "/no/such/claim_identity.py" and which has no assign
When the same call is made
Then it returns open 0, and afterwards sys.modules["claim_identity"].__file__ resolves to the tool root's
  gen/claim-identity/claim_identity.py
```
