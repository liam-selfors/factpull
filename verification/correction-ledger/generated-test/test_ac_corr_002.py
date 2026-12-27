# hotdocs-criterion: sha256:d192856aea52db872a79ae4be956d3a887a7f92f42ddf8041c9bee89726b269d
"""AC-CORR-002: apply corrects every active reading of a statement, and gives
each correction its status and reason."""

import copy
from dataclasses import dataclass, field as dc_field

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    """Stand-in with the fields of fact-ledger's Ledger, in order."""

    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


QUOTE_B = "The Alder contract is 10,000."


def _run(run_id, source_id, content_hash, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest-" + run_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


# claim keys as fact-ledger claim_key writes them for these facts
CLAIM_KEYS = {
    ("contract", "value"): "attribute|contract|alder|value",
    ("contract", "deposit"): "attribute|contract|alder|deposit",
    ("project", "Value"): "attribute|project|alder|value",
}


def _obs(obs_id, run, message_id, claim_id, entity_type, entity_name, attribute, value, quote):
    fact = {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": run["source_id"],
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": obs_id,
        "run_id": run["run_id"],
        "claim_key": CLAIM_KEYS[(entity_type, attribute)],
        "fact": fact,
        "message_id": message_id,
        "claim_id": claim_id,
    }


RA = _run("ra", "a.eml", "ha", 1)
RB = _run("rb", "b.eml", "hb", 1)
RB2 = _run("rb2", "b.eml", "hb", 2)
CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def _observations(ob_value="10000", ob_quote=QUOTE_B, with_ob=True):
    oa = _obs("oa", RA, "m1", "c0", "contract", "Alder", "value", "1000", "Alder is 1,000.")
    ob = _obs("ob", RB, "m2", "c1", "contract", "Alder", "value", ob_value, ob_quote)
    oc = _obs("oc", RB, "m2", "c2", "contract", "Alder", "deposit", "10000", QUOTE_B)
    od = _obs("od", RB, "m3", "c1", "contract", "Alder", "value", "10000",
              "Still 10,000 as far as I know.")
    ob2 = _obs("ob2", RB2, "m2", "c9", "project", "alder", "Value", ob_value, ob_quote)
    if with_ob:
        return [oa, ob, oc, od, ob2]
    return [oa, oc, od]


def _ledger(observations):
    return Ledger(
        runs=copy.deepcopy([RA, RB, RB2]),
        observations=copy.deepcopy(observations),
        events=[],
    )


def _record(entity_type=None):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
        "value": "1000",
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": QUOTE_B,
            "stated_value": "10000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": entity_type,
        },
    }


def _extra(obs, name):
    if name in obs:
        return obs[name]
    return obs["fact"].get(name)


def _assert_corrected(original, got):
    assert got["fact"]["value"] == "1000"
    assert _extra(got, "stated_value") == "10000"
    assert _extra(got, "correction_id") == "x1"
    stripped = copy.deepcopy(got)
    for d in (stripped, stripped["fact"]):
        d.pop("stated_value", None)
        d.pop("correction_id", None)
    stripped["fact"]["value"] = original["fact"]["value"]
    assert stripped == original


def test_source_wrong_corrects_every_pass_reading():
    obs = _observations()
    ledger = _ledger(obs)
    before = copy.deepcopy(ledger)
    c = _record()
    result = correction_ledger.apply(ledger, dict(CURRENT), [copy.deepcopy(c)])

    got = list(field(result, "observations"))
    assert len(got) == 5
    oa, ob, oc, od, ob2 = obs
    assert got[0] == oa
    _assert_corrected(ob, got[1])
    assert got[2] == oc
    assert got[3] == od
    _assert_corrected(ob2, got[4])

    assert list(field(result, "statuses")) == [correction_ledger.status_row(c, "applied", None)]
    assert dict(field(result, "notes")) == {
        "attribute|contract|alder|value": "source corrected: x1",
        "attribute|project|alder|value": "source corrected: x1",
    }
    assert ledger == before


def test_entity_type_given_corrects_only_that_type():
    obs = _observations()
    c = _record(entity_type="contract")
    result = correction_ledger.apply(_ledger(obs), dict(CURRENT), [c])
    got = list(field(result, "observations"))
    assert len(got) == 5
    oa, ob, oc, od, ob2 = obs
    assert got[0] == oa
    _assert_corrected(ob, got[1])
    assert got[2] == oc
    assert got[3] == od
    assert got[4] == ob2


def test_source_now_agrees():
    obs = _observations(ob_value="1000", ob_quote="The Alder contract is 1,000.")
    c = _record()
    result = correction_ledger.apply(_ledger(obs), dict(CURRENT), [c])
    assert list(field(result, "statuses")) == [
        correction_ledger.status_row(c, "not_applied", "source_now_agrees")
    ]
    assert list(field(result, "observations")) == obs


def test_source_now_states_other_value():
    obs = _observations(ob_value="12000")
    c = _record()
    result = correction_ledger.apply(_ledger(obs), dict(CURRENT), [c])
    assert list(field(result, "statuses")) == [
        correction_ledger.status_row(c, "not_applied", "source_now_states 12000")
    ]
    assert list(field(result, "observations")) == obs


def test_statement_gone():
    obs = _observations(with_ob=False)
    c = _record()
    result = correction_ledger.apply(_ledger(obs), dict(CURRENT), [c])
    assert list(field(result, "statuses")) == [
        correction_ledger.status_row(c, "not_applied", "statement_gone")
    ]
    assert list(field(result, "observations")) == obs


def test_withdrawn_correction_is_not_applied():
    obs = _observations()
    c = _record()
    w = copy.deepcopy(c)
    w["action"] = "withdrawn"
    w["at"] = "2026-12-27T10:00:00Z"
    w["note"] = "mistaken"
    result = correction_ledger.apply(_ledger(obs), dict(CURRENT), [c, w])
    assert list(field(result, "observations")) == obs
    statuses = list(field(result, "statuses"))
    assert len(statuses) == 1
    assert field(statuses[0], "correction_id") == "x1"
    assert field(statuses[0], "status") == "withdrawn"