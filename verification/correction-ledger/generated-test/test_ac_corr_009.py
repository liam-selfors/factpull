# hotdocs-criterion: sha256:f8793a287e34db2e8d0865edd4cb5c5e4cca683395c7ad8147325f2175483938
import json
import os
import shlex

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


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
    "value_type",
    "target_type",
    "target_name",
    "relation",
    "quote",
    "location",
    "confidence",
    "stated_value",
    "correction_id",
    "entered_by",
)


def _row(**given):
    row = {name: None for name in COLUMNS}
    row.update(
        {
            "kind": "attribute",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "Alder is owned by Bo.",
            "claim_key": "K",
            "entity_type": "contract",
        }
    )
    row.update(given)
    return row


def _run(run_id, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.eml",
        "content_hash": "hb",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest-" + run_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


def test_ac_corr_009_command_quotes_value_and_note(tmp_path):
    d = str(tmp_path / "ledger")
    os.makedirs(d)
    _write_jsonl(os.path.join(d, "runs.jsonl"), [_run("r1", 1), _run("r2", 2)])
    record = {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "verb": "source_wrong",
        "value": "Jane Smith",
        "note": 'she said "yes"',
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "Alder is owned by Bo.",
            "stated_value": "Bo",
            "entity_name": "Alder",
            "attribute": "owner",
            "entity_type": None,
        },
    }
    _write_jsonl(os.path.join(d, correction_ledger.FILE), [record])

    rows = [
        _row(
            observation_id="c1",
            run_id="r1",
            entity_name="Alder",
            attribute="owner",
            value="Jane Smith",
            stated_value="Bo",
            correction_id="x1",
        ),
        _row(
            observation_id="o2",
            run_id="r2",
            entity_name="Alder contract",
            attribute="owned_by",
            value="bo",
        ),
    ]

    result = correction_ledger.uncovered(d, rows, {"b.eml": "hb"})

    assert len(result) == 1
    command = field(result[0], "command")
    expected = (
        "factpull correct --id o2 "
        + shlex.quote("Jane Smith")
        + " --source-wrong --note "
        + shlex.quote('she said "yes"')
    )
    assert command == expected
    assert shlex.split(command) == [
        "factpull",
        "correct",
        "--id",
        "o2",
        "Jane Smith",
        "--source-wrong",
        "--note",
        'she said "yes"',
    ]