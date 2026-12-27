# hotdocs-criterion: sha256:3b2f9c627c7f5d5f45afab1bb851028b685d9425620234518744360c7827c529
import copy
import dataclasses

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


SOURCE = "b.eml"
HASH = "a" * 64
CURRENT = {SOURCE: HASH}
QUOTE = "The Alder contract is 10,000."
CLAIM_KEY = "attribute|contract|alder|value"


def _target(stated_value="10,000"):
    return {
        "kind": "statement",
        "source_id": SOURCE,
        "message_id": "m2",
        "quote": QUOTE,
        "stated_value": stated_value,
        "entity_name": "Alder",
        "attribute": "value",
        "entity_type": None,
    }


def _record(cid="x1", actor="person:liam", value="1000", stated_value="10,000", at="2026-12-26T10:00:00Z"):
    return {
        "correction_id": cid,
        "at": at,
        "action": "corrected",
        "actor": actor,
        "note": "per invoice",
        "verb": "source_wrong",
        "target": _target(stated_value),
        "value": value,
    }


def _ledger(ob_value):
    run = {
        "run_id": "run0000000000001",
        "kind": "extract",
        "source_id": SOURCE,
        "content_hash": HASH,
        "model": "model-a",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": "digest1",
        "started_at": "2026-12-01T00:00:00Z",
    }
    fact = {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "value",
        "value": ob_value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": SOURCE,
            "location": {"row": None, "column": None, "pointer": None, "start": 0, "end": len(QUOTE), "page": None},
            "quote": QUOTE,
            "confidence": 0.9,
        },
    }
    ob = {
        "observation_id": "ob00000000000001",
        "run_id": run["run_id"],
        "claim_key": CLAIM_KEY,
        "fact": fact,
        "message_id": "m2",
    }
    ledger = Ledger(runs=[run], observations=[ob], events=[])
    return ledger, copy.deepcopy(ob)


def _status(applied, cid):
    rows = [r for r in field(applied, "statuses") if field(r, "correction_id") == cid]
    assert len(rows) == 1, field(applied, "statuses")
    return rows[0]


def _apply(tmp_path, ledger, records):
    runs_before = copy.deepcopy(ledger.runs)
    obs_before = copy.deepcopy(ledger.observations)
    recs_before = copy.deepcopy(records)
    result = correction_ledger.apply(ledger, dict(CURRENT), records, repo_root=str(tmp_path))
    assert ledger.runs == runs_before
    assert ledger.observations == obs_before
    assert records == recs_before
    return result


def test_source_wrong_applied_with_copy(tmp_path):
    ledger, ob = _ledger("10,000")
    result = _apply(tmp_path, ledger, [_record()])
    row = _status(result, "x1")
    assert field(row, "status") == "applied"
    obs = field(result, "observations")
    copies = [o for o in obs if o.get("fact", {}).get("value") == "1000"]
    assert len(copies) == 1, obs
    c = copies[0]
    assert c["fact"]["entity_name"] == "Alder"
    assert c["fact"]["attribute"] == "value"
    assert c["fact"]["evidence"]["quote"] == QUOTE
    assert c.get("message_id") == "m2"
    assert c.get("claim_key") == ob["claim_key"]
    stated = c.get("stated_value", c["fact"].get("stated_value"))
    assert stated == "10,000"
    assert c.get("correction_id", c["fact"].get("correction_id")) == "x1"
    assert not any(o.get("fact", {}).get("value") == "10,000" for o in obs)


def test_stated_value_compared_as_value(tmp_path):
    ledger, _ = _ledger("10,000")
    result = _apply(tmp_path, ledger, [_record(stated_value="10000")])
    assert field(_status(result, "x1"), "status") == "applied"


def test_source_now_agrees(tmp_path):
    ledger, ob = _ledger("1,000")
    result = _apply(tmp_path, ledger, [_record()])
    row = _status(result, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_agrees"
    obs = field(result, "observations")
    assert ob in obs
    assert len(obs) == 1


def test_source_now_states_other_value(tmp_path):
    ledger, ob = _ledger("12,000")
    result = _apply(tmp_path, ledger, [_record()])
    row = _status(result, "x1")
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_states 12000"
    assert ob in field(result, "observations")


def test_equal_values_not_disputed(tmp_path):
    ledger, _ = _ledger("10,000")
    c = _record()
    d = _record(cid="x2", actor="person:mia", value="1,000", at="2026-12-26T11:00:00Z")
    result = _apply(tmp_path, ledger, [c, d])
    s1 = _status(result, "x1")
    s2 = _status(result, "x2")
    assert field(s1, "status") != "disputed"
    assert field(s2, "status") != "disputed"