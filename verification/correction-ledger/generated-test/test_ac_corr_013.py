# hotdocs-criterion: sha256:9442f2101d98bee3203efd22668cc5bcf6167b6dcdcdddd76a947b2f9c1f272a
import json
import os

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


COLUMNS = (
    "observation_id",
    "run_id",
    "claim_key",
    "kind",
    "source_id",
    "message_id",
    "entity_type",
    "entity_name",
    "attribute",
    "value",
    "quote",
    "location",
    "stated_value",
    "correction_id",
    "entered_by",
)


def _row(observation_id, run_id, claim_key, attribute, value, quote, location, stated_value, correction_id):
    row = {c: None for c in COLUMNS}
    row.update(
        {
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
        }
    )
    return row


def test_ac_corr_013_uncovered_readings_of_the_same_words(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()

    runs = []
    for run_id, pass_no in (("rb1", 1), ("rb2", 2)):
        runs.append(
            {
                "run_id": run_id,
                "kind": "extraction",
                "source_id": "b.eml",
                "content_hash": "hb",
                "model": "m",
                "prompt_version": "p",
                "pass_no": pass_no,
                "output_digest": "d",
                "started_at": "2026-12-20T10:00:00Z",
            }
        )
    _write_jsonl(str(d / "runs.jsonl"), runs)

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
    _write_jsonl(str(d / correction_ledger.FILE), [record_c])

    rows = [
        _row("c1", "rb1", "K", "value", "1000", "the Alder contract is worth 10,000", "chars 40-74", "10,000", "x1"),
        _row("u1", "rb2", "K2", "contract_value", "10,000", "the Alder contract is worth 10,000", "chars 40-74", None, None),
        _row("u2", "rb2", "K3", "deposit", "10,000", "A deposit of 10,000 is due.", "chars 80-107", None, None),
        _row("u3", "rb2", "K4", "worth", "10000", "Alder  contract is worth 10,000", "chars 44-74", None, None),
        _row("u4", "rb2", "K5", "price", "10,000", "worth 10,000 in all", None, None, None),
        _row("u5", "rb2", "K6", "amount", "10,000", "10,000", "chars 68-74", None, None),
    ]

    result = correction_ledger.uncovered(str(d), rows, {"b.eml": "hb"})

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
        'contract "Alder contract" contract_value. Run: ' + expected_command
    )
    assert field(u1, "message") == expected_message
    assert field(u1, "command") == expected_command