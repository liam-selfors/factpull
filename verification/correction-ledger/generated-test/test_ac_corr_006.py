# hotdocs-criterion: sha256:1b61434e5c6fb3f6ce0313825da15898d9878544c914749fe260f4ffd2c13888
import json
import os

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def _run(run_id, content_hash, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.eml",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest-" + run_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


def _target():
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": "Alder is 10,000.",
        "stated_value": "10,000",
        "entity_name": "Alder",
        "attribute": "value",
        "entity_type": None,
    }


def _correction(verb="source_wrong", value="1000", action="corrected", at="2026-12-26T10:00:00Z"):
    return {
        "correction_id": "x1",
        "at": at,
        "action": action,
        "actor": "person:liam",
        "note": "per invoice",
        "verb": verb,
        "target": _target(),
        "value": value,
    }


def _make_dir(tmp_path, name, corrections):
    d = tmp_path / name
    d.mkdir()
    _write_jsonl(
        str(d / "runs.jsonl"),
        [_run("rb1", "hb", 1), _run("rb2", "hb", 2), _run("rbx", "hx", 1)],
    )
    _write_jsonl(str(d / "observations.jsonl"), [])
    _write_jsonl(str(d / "audit.jsonl"), [])
    _write_jsonl(str(d / correction_ledger.FILE), corrections)
    return str(d)


def _row(observation_id, run_id, **kw):
    row = {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_key": "K",
        "kind": "attribute",
        "source_id": "b.eml",
        "message_id": "m2",
        "entity_type": None,
        "entity_name": None,
        "entity_key": None,
        "attribute": None,
        "value": None,
        "value_type": None,
        "stated_value": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "quote": "Alder is 10,000.",
        "location": None,
        "confidence": None,
        "correction_id": None,
        "entered_by": None,
    }
    row.update(kw)
    return row


def _rows():
    c1 = _row("c1", "rb1", entity_type="contract", entity_name="Alder", attribute="value",
              value="1000", stated_value="10,000", correction_id="x1")
    o2 = _row("o2", "rb2", entity_type="contract", entity_name="Alder contract",
              attribute="contract_value", value="10,000")
    o3 = dict(o2, observation_id="o3", claim_key="K2")
    o4 = dict(o2, observation_id="o4", value="7")
    ox = dict(o2, observation_id="ox", run_id="rbx")
    return c1, o2, o3, o4, ox


def _expected(oid, value, command=None):
    if command is None:
        command = 'factpull correct --id ' + oid + ' 1000 --source-wrong --note "per invoice"'
    return {
        "correction_id": "x1",
        "observation_id": oid,
        "source_id": "b.eml",
        "entity_type": "contract",
        "entity_name": "Alder contract",
        "attribute": "contract_value",
        "value": value,
        "message": "correction x1 doesn't cover it: another reading in the same message states "
                   + value + ': contract "Alder contract" contract_value. Run: ' + command,
        "command": command,
    }


def _as_dicts(result):
    keys = ["correction_id", "observation_id", "source_id", "entity_type", "entity_name",
            "attribute", "value", "message", "command"]
    return [{k: field(r, k) for k in keys} for r in result]


def test_uncovered_finds_other_readings_of_same_words(tmp_path):
    d = _make_dir(tmp_path, "a", [_correction()])
    c1, o2, o3, o4, ox = _rows()
    result = correction_ledger.uncovered(d, [c1, o2, o3, o4, ox], {"b.eml": "hb"})
    assert _as_dicts(result) == [_expected("o2", "10,000"), _expected("o3", "10,000")]
    assert result[0] == _expected("o2", "10,000")


def test_uncovered_same_claim_key_other_quote(tmp_path):
    d = _make_dir(tmp_path, "b", [_correction()])
    c1, o2, o3, o4, ox = _rows()
    o5 = dict(o2, observation_id="o5", quote="Alder contract: 10000", value="10000")
    result = correction_ledger.uncovered(d, [c1, o2, o3, o4, o5, ox], {"b.eml": "hb"})
    assert _as_dicts(result) == [
        _expected("o2", "10,000"),
        _expected("o3", "10,000"),
        _expected("o5", "10000"),
    ]


def test_uncovered_withdrawn_correction_is_silent(tmp_path):
    d = _make_dir(tmp_path, "c", [
        _correction(),
        _correction(action="withdrawn", at="2026-12-27T10:00:00Z"),
    ])
    c1, o2, o3, o4, ox = _rows()
    result = correction_ledger.uncovered(d, [c1, o2, o3, o4, ox], {"b.eml": "hb"})
    assert list(result) == []


def test_uncovered_not_a_fact_command(tmp_path):
    d = _make_dir(tmp_path, "e", [_correction(verb="not_a_fact", value=None)])
    c1, o2, o3, o4, ox = _rows()
    result = correction_ledger.uncovered(d, [c1, o2, o3, o4, ox], {"b.eml": "hb"})
    assert len(result) >= 1
    first = result[0]
    assert field(first, "observation_id") == "o2"
    assert field(first, "command") == 'factpull correct --id o2 --not-a-fact --note "per invoice"'
    assert field(first, "message") == (
        "correction x1 doesn't cover it: another reading in the same message states 10,000: "
        'contract "Alder contract" contract_value. Run: '
        'factpull correct --id o2 --not-a-fact --note "per invoice"'
    )