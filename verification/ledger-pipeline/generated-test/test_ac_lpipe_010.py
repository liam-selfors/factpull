# hotdocs-criterion: sha256:01c0877c01a99fba614ea3fbb0a87d4665e03bb27e49379d36c370ace78ad205
import hashlib
import json
import os

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


ATTR_KEY = "attribute|decision|case|thickness"
ENTITY_KEY = "entity|decision|case"


def make_fact(kind, entity_type, entity_name, attribute=None, value=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def extractions():
    t2 = make_fact("attribute", "decision", "Case", "thickness", "2 cm")
    t3 = make_fact("attribute", "decision", "Case", "thickness", "3 cm")
    e1 = make_fact("entity", "decision", "Case")
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[e1, None], [t2, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[t3, None]]}
    return [x1, x2]


def append_event(ledger_dir, event):
    os.makedirs(ledger_dir, exist_ok=True)
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def normalize_current(current):
    return {k: list(v) for k, v in dict(current).items()}


def normalize_fact_claims(fact_claims):
    return [list(x) for x in fact_claims]


def test_ac_lpipe_010(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    # Case 1: a resolution on the value_conflict item is reported.
    d = str(tmp_path / "ledger_d")
    append_event(d, {
        "event_id": "e0",
        "at": "2026-12-09T10:00:00Z",
        "discrepancy_id": discrepancy_id("value_conflict", ATTR_KEY),
        "action": "resolved",
        "actor": "person:reviewer",
        "note": "checked",
        "value": "2.5 cm",
        "fingerprint": "2 cm|3 cm",
    })
    build = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root))
    assert normalize_fact_claims(field(build, "fact_claims")) == [
        [ENTITY_KEY, ATTR_KEY], [ATTR_KEY]]
    assert normalize_current(field(build, "current")) == {
        ATTR_KEY: ["2.5 cm", {"actor": "person:reviewer", "at": "2026-12-09T10:00:00Z", "note": "checked"}]}

    # Case 2: an empty ledger gives the claim batch's current value and no resolution.
    e = str(tmp_path / "ledger_e")
    build2 = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=e, model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root))
    claim_batch = None
    for batch in field(build2, "batches"):
        if field(batch, "entity") == "claim":
            claim_batch = batch
            break
    assert claim_batch is not None
    columns = list(field(claim_batch, "columns"))
    key_i = columns.index("claim_key")
    cur_i = columns.index("current_value")
    rows = [r for r in field(claim_batch, "rows") if r[key_i] == ATTR_KEY]
    assert len(rows) == 1
    expected_value = rows[0][cur_i]
    current2 = normalize_current(field(build2, "current"))
    assert ATTR_KEY in current2
    assert current2[ATTR_KEY] == [expected_value, None]

    # Case 3: a later resolution on the superseded item wins.
    append_event(d, {
        "event_id": "e1",
        "at": "2026-12-10T10:00:00Z",
        "discrepancy_id": discrepancy_id("superseded", ATTR_KEY),
        "action": "resolved",
        "actor": "person:ann",
        "note": "invoice",
        "value": "3 cm",
        "fingerprint": None,
    })
    build3 = ledger_pipeline.record_and_detect(
        extractions(), {"s": "h"}, ledger_dir=d, model_name="m",
        now="2026-12-10T11:00:00Z", repo_root=str(repo_root))
    current3 = normalize_current(field(build3, "current"))
    assert ATTR_KEY in current3
    assert current3[ATTR_KEY] == [
        "3 cm", {"actor": "person:ann", "at": "2026-12-10T10:00:00Z", "note": "invoice"}]