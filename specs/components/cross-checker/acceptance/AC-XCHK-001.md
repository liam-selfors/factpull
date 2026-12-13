# AC-XCHK-001

Covers: R-XCHK-001
Kind: generated-test

```gherkin
When label_columns is called with ([["a1", None], ["b2", "x"]], 2), ([["", None]], 2), ([["Yes"], ["yes"]], 1) and ([["12", "a"]], 1)
Then it returns [0, 1], [], [] and []

Given tables T1 {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
    "rows": [["case material", "rubber"], ["power source", "kinetic and battery"], ["fan", "none"]]} and
  T2 {"source_id": "sources/deals.csv", "entity": "deals", "columns": ["deal", "originator", "value"],
    "rows": [["Central Maine Power", "Ader, Jeff", "5000000"], ["NEPOOL ICAP sale", "Ader, Jeff", "40000"]]},
  parties [{"kind": "person", "members": [{"member_kind": "entity", "member_ref": "1", "name": "Jeff Ader"},
    {"member_kind": "table_row", "member_ref": "deals:2:originator", "name": "Ader, Jeff"}]}],
  claims (types.SimpleNamespace, subject and current_value None unless stated), in this order:
    c1 claim_key "k1", attribute decision "Case material", subject "value", current_value "plastic";
    c2 "k2", entity action_item "reallocate Central Maine Power value to Llodra";  c3 "k3", entity person "Jeff Ader";
    c4 "k4", relationship decision "Case material", subject "owned_by";  c5 "k5", entity open_question "power source choice";
    c6 "k6", entity decision "Empower sources";  c7 "k7", entity risk "rubber";  c8 "k8", entity decision "fan speed",
  and a stub call that records its arguments and returns {"checks": []}
When find_cross_source(claims, [T1, T2], parties, model="m", call=stub, cache_dir="c") is called
Then it returns [] and the stub was called once, as stub(CHECK_PROMPT, prompt, CHECK_SCHEMA, model="m", cache_dir="c"), with prompt
  exactly the four lines, joined by "\n":
  '1. Claim: decision "Case material": value = plastic | Row 1 of spec (sources/spec.csv): item=case material; choice=rubber'
  '2. Claim: action_item "reallocate Central Maine Power value to Llodra" | Row 1 of deals (sources/deals.csv): deal=Central Maine Power; originator=Ader, Jeff; value=5000000'
  '3. Claim: person "Jeff Ader" | Row 2 of deals (sources/deals.csv): deal=NEPOOL ICAP sale; originator=Ader, Jeff; value=40000'
  '4. Claim: risk "rubber" | Row 1 of spec (sources/spec.csv): item=case material; choice=rubber'

Given a table {"source_id": "s", "entity": "t", "columns": ["name"], "rows": [["widget1"], ["widget2"], ["widget3"], ["widget4"],
  ["widget5"], ["widget6"]]} and one claim "kw", entity decision "widget1 widget2 widget3 widget4 widget5 widget6"
When find_cross_source([claim], [table], [], model="m", call=stub) is called with a fresh stub
Then the stub's prompt has 5 lines, for rows 1 to 5

When find_cross_source(claims, [T1, T2], parties, model=None, call=stub) is called with a fresh stub
Then it returns [] and the stub is not called
```
