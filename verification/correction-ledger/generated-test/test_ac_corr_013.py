# hotdocs-criterion: sha256:1dd0e61d35334b34b325004dbe2d98133a223fc07880bb3bc29485f1e96ee3a1
import json
import os

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _row(observation_id, run_id, claim_key, attribute, value, quote, location, stated_value, correction_id):
    return {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_key": claim_key,
        "kind": "attribute",
        "source_id": "b.eml",
        "message_id": "m2",
        "entity_type": "contract",
        "entity_name": "Alder contract",
        "attribute": attribute,
        "value": value,
        "quote": quote,
        "location": location,
        "stated_value": stated_value,
        "correction_id": correction_id,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "confidence": None,
        "entered_by": None,
    }


def test_ac_corr_013_uncovered_readings_of_same_words(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()

    runs = []
    for run_id, pass_no in (("rb1", 1), ("rb2", 2)):
        runs.append({
            "run_id": run_id,
            "kind": "extraction",
            "source_id": "b.eml",
            "content_hash": "hb",
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": "d",
            "started_at": "2026-12-20T10:00:00Z",
        })
    _write_jsonl(os.path.join(str(d), "runs.jsonl"), runs)

    record_c = {
        "correction_id": "x1",
        "action": "corrected",
        "actor": "person:liam",
        "at": "2026-12-26T10:00:00Z",
        "note": "n",
        "verb": "source_wrong",
        "value": "1000",
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "the Alder contract is worth 10,000",
            "stated_value": "10,000",
            "entity_name": "Alder contract",
            "attribute": "value",
            "entity_type": None,
        },
    }
    _write_jsonl(os.path.join(str(d), "corrections.jsonl"), [record_c])

    rows = [
        _row("c1", "rb1", "K", "value", "1000", "the Alder contract is worth 10,000", "chars 40-74", "10,000", "x1"),
        _row("u1", "rb2", "K2", "contract_value", "10,000", "the Alder contract is worth 10,000", "chars 40-74", None, None),
        _row("u2", "rb2", "K3", "deposit", "10,000", "A deposit of 10,000 is due.", "chars 80-107", None, None),
        _row("u3", "rb2", "K4", "worth", "10000", "Alder  contract is worth 10,000", "chars 44-74", None, None),
        _row("u4", "rb2", "K5", "price", "10,000", "worth 10,000 in all", None, None, None),
        _row("u5", "rb2", "K6", "amount", "10,000", "10,000", "chars 68-74", None, None),
    ]

    result = correction_ledger.uncovered(str(d), rows, {"b.eml": "hb"})
    result = list(result)

    ids = [field(r, "observation_id") for r in result]
    assert ids == ["u1", "u3", "u5"]
    assert "u2" not in ids
    assert "u4" not in ids
    for r in result:
        assert field(r, "correction_id") == "x1"

    u1 = result[0]
    expected_command = 'factpull correct --id u1 1000 --source-wrong --note "n"'
    expected_message = (
        "correction x1 doesn't cover it: another reading in the same message states 10,000: "
        'contract "Alder contract" contract_value. Run: '
        + expected_command
    )
    assert field(u1, "message") == expected_message
    assert field(u1, "command") == expected_command