# AC-HERASE-001

Covers: R-HERASE-001
Kind: generated-test

```gherkin
When match_name is called with ("zoe", "Zoe's notes"), ("ZOË", "zoe" + "\u0308" + " said"), ("ada", "Adams"),
  ("  ", "x") and ("ada", None)
Then it returns True, True, False, False and False

Given the fixture of history-store's AC-HIST-002 (recorded with history-store's record) where customers holds ("c1", "Zoë", "Oslo") and ("c2", "Bo", "Rome"), recorded once
  (build 1), then c1's city set to "Bergen" and recorded again (build 2), and the SHA-256 of the history file
When erase("duckdb", d/"cur.duckdb", "", name="ZOE" + "\u0308") is called
Then it returns keys {"customers": ["c1"]}, versions 2, applied False, and the file's SHA-256 is unchanged

When erase is called with the same name and apply=True, factpull "0.1.0a6"
Then it returns the same keys and versions with applied True; customers holds no version of c1 and both of c2's
  rows are unchanged; row_state has no customers row c1; erase_log holds one row with tables 1, keys 1, versions 2
And the history file's raw bytes contain none of the UTF-8 forms of "Zoë", "ZOË", "zoë" and their NFD forms
  (each searched with bytes.find), while they did before the erase
And neither d/"cur.history.duckdb.tmp", d/"cur.history.duckdb.wal" nor d/"cur.history.duckdb.tmp.wal" exists
And history-store's check returns {"format": 1, "builds": 2}

When history-store's record is called again with nothing changed in the current file (c1 still holds "Zoë", "Bergen")
Then it returns versions 1, tables ["customers"], and customers again has one version of c1

Given the fixture with claim rows ("k1", ..., "id1") and ("k2", ..., "id2") and claim_value rows for both, recorded once
When erase is called with claim_ids {"id1"}, entity_keys {"decision|ship friday"} and apply=True
Then it returns keys {"claim": ["id1"], "claim_value": ["id1|small"], "decision": ["decision|ship friday"],
  "entity": ["decision|ship friday"]}, and id2's versions are unchanged

Given a directory with a current file and no history
When erase is called with name "Bo" and apply=True
Then it returns keys {}, versions 0, and no history file is created
```
