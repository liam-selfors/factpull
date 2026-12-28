# hotdocs-criterion: sha256:0226aee9eed7c50e374ebf91f0aee9f4915d01f32184b77c4f6024ea8f58c741
import copy
from dataclasses import dataclass, field as dc_field

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    )


CURRENT = {"b.docx": "hb"}


def _run(run_id, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.docx",
        "content_hash": "hb",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest-" + run_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


def _obs(observation_id, run_id, message_id, entity_type, quote, value="10,000"):
    fact = {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": "Alder",
        "attribute": "value",
        "value": value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "b.docx",
            "location": None,
            "quote": quote,
            "confidence": 0.9,
        },
    }
    key = _claim_key(fact)
    return {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_key": key,
        "claim_id": key,
        "fact": fact,
        "message_id": message_id,
    }


def _base_observations():
    return [
        _obs("o1", "r1", "b.docx#4", "contract", "The Alder contract is 10,000."),
        _obs("o2", "r2", "b.docx#4", "project", "Alder contract is 10,000"),
        _obs("o3", "r1", "b.docx#9", "contract", "Still 10,000 as far as I know."),
    ]


def _ledger(observations):
    return Ledger(
        runs=[_run("r1", 1), _run("r2", 2)],
        observations=observations,
        events=[],
    )


def _record(quote="The Alder contract is 10,000.", message_id="b.docx#4"):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "note": "per invoice",
        "verb": "source_wrong",
        "value": "1,000",
        "target": {
            "kind": "statement",
            "source_id": "b.docx",
            "message_id": message_id,
            "quote": quote,
            "stated_value": "10,000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }


def _by_id(applied):
    out = {}
    for o in field(applied, "observations"):
        out[field(o, "observation_id")] = o
    return out


def _stated_value(o):
    if "stated_value" in o:
        return o["stated_value"]
    return o["fact"].get("stated_value")


def _assert_corrected(o, original):
    assert o["fact"]["value"] == "1,000"
    assert _stated_value(o) == "10,000"
    assert o["correction_id"] == "x1"
    assert o["run_id"] == original["run_id"]
    assert o["message_id"] == original["message_id"]
    assert o["claim_key"] == original["claim_key"]
    assert o["fact"]["entity_name"] == original["fact"]["entity_name"]
    assert o["fact"]["attribute"] == original["fact"]["attribute"]
    assert o["fact"]["evidence"]["quote"] == original["fact"]["evidence"]["quote"]


def _assert_unchanged(o, original):
    assert o == original


def _run_apply(observations, record):
    ledger = _ledger(observations)
    ledger_before = copy.deepcopy(ledger)
    record_before = copy.deepcopy(record)
    applied = correction_ledger.apply(ledger, dict(CURRENT), [record])
    assert ledger == ledger_before
    assert record == record_before
    return applied


def _single_status(applied):
    statuses = list(field(applied, "statuses"))
    assert len(statuses) == 1
    row = statuses[0]
    assert field(row, "correction_id") == "x1"
    return row


def test_exact_statement_corrects_every_pass_reading():
    observations = _base_observations()
    originals = {o["observation_id"]: copy.deepcopy(o) for o in observations}
    applied = _run_apply(observations, _record())
    by_id = _by_id(applied)
    assert list(by_id) == ["o1", "o2", "o3"]
    _assert_corrected(by_id["o1"], originals["o1"])
    _assert_corrected(by_id["o2"], originals["o2"])
    _assert_unchanged(by_id["o3"], originals["o3"])
    row = _single_status(applied)
    assert field(row, "status") == "applied"
    assert field(row, "reason") is None


def test_quote_changed_still_applies():
    observations = _base_observations()
    originals = {o["observation_id"]: copy.deepcopy(o) for o in observations}
    applied = _run_apply(observations, _record(quote="The contract with Alder is 10,000."))
    by_id = _by_id(applied)
    assert list(by_id) == ["o1", "o2", "o3"]
    _assert_corrected(by_id["o1"], originals["o1"])
    _assert_corrected(by_id["o2"], originals["o2"])
    _assert_unchanged(by_id["o3"], originals["o3"])
    row = _single_status(applied)
    assert field(row, "status") == "applied"
    assert field(row, "reason") == "quote_changed"


def test_message_changed_applies_to_same_quote():
    observations = _base_observations()
    originals = {o["observation_id"]: copy.deepcopy(o) for o in observations}
    applied = _run_apply(observations, _record(message_id="b.docx#3"))
    by_id = _by_id(applied)
    assert list(by_id) == ["o1", "o2", "o3"]
    _assert_corrected(by_id["o1"], originals["o1"])
    _assert_unchanged(by_id["o2"], originals["o2"])
    _assert_unchanged(by_id["o3"], originals["o3"])
    row = _single_status(applied)
    assert field(row, "status") == "applied"
    assert field(row, "reason") == "message_changed"


def test_source_now_states_another_value():
    observations = _base_observations() + [
        _obs("o4", "r1", "b.docx#3", "contract", "Alder is 12,000.", value="12,000")
    ]
    originals = copy.deepcopy(observations)
    applied = _run_apply(observations, _record(message_id="b.docx#3"))
    result = list(field(applied, "observations"))
    assert result == originals
    row = _single_status(applied)
    assert field(row, "status") == "not_applied"
    assert field(row, "reason") == "source_now_states 12000"