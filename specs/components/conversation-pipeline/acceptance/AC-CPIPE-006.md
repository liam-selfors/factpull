# AC-CPIPE-006

Covers: R-CPIPE-004
Kind: generated-test

```gherkin
Given a source (types.SimpleNamespace) "sources/b.vtt" (text/vtt, content_hash "h") holding
    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada Lovelace>The case material is plastic.\n",
  an empty temporary directory d, a table {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
    "rows": [["case material", "rubber"]]}, and a stub call that records its arguments and returns, by the schema's properties,
    {"groups": []} for "groups", {"pairs": []} for "pairs", {"links": []} for "links",
    {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]} for "checks", and otherwise
    {"facts": [{"kind": "entity", "entity_type": "decision", "entity_name": "case material", "quote": "case material is plastic",
    "confidence": 0.9}]}
When build_conversations([source], model="m", call=stub, ledger_dir=str(d/"led"), now="2026-12-12T10:00:00Z", tables=[table])
  is called
Then the result's ledger has parties 1 (the speaker Ada Lovelace), open 1 and open_by_kind {"cross_source": 1}
And the model's entity type names include "party" and "party_member"
```
