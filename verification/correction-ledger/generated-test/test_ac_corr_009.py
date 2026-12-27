# hotdocs-criterion: sha256:7d14e03f587c65345e3cc9f2855d6a72f0bcecb968a431f761da88251077c612
import json
import os
import shlex

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def make_run(run_id, pass_no):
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


OBSERVATION_COLUMNS = (
    "observation_id",
    "run_id",
    "claim_key",
    "kind",
    "source_id",
    "message_id",
    "quote",
    "entity_type",
    "entity_name",
    "attribute",
    "value",
    "stated_value",
    "correction_id",
    "value_type",
    "target_type",
    "target_name",
    "relation",
    "confidence",
    "location",
    "entered_by",
)


def make_row(**given):
    row = {name: None for name in OBSERVATION_COLUMNS}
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


def test_ac_corr_009_command_quotes_value_and_note(tmp_path):
    d = str(tmp_path / "ledger")
    os.makedirs(d)

    write_jsonl(os.path.join(d, "runs.jsonl"), [make_run("r1", 1), make_run("r2", 2)])

    note = 'she said "yes"'
    record = {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "verb": "source_wrong",
        "value": "Jane Smith",
        "note": note,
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
    write_jsonl(os.path.join(d, correction_ledger.FILE), [record])

    c1 = make_row(
        observation_id="c1",
        run_id="r1",
        entity_name="Alder",
        attribute="owner",
        value="Jane Smith",
        stated_value="Bo",
        correction_id="x1",
    )
    o2 = make_row(
        observation_id="o2",
        run_id="r2",
        entity_name="Alder contract",
        attribute="owned_by",
        value="bo",
    )

    result = correction_ledger.uncovered(d, [c1, o2], {"b.eml": "hb"}, repo_root=os.getcwd())

    assert len(result) == 1
    command = field(result[0], "command")

    expected = (
        "factpull correct --id o2 "
        + shlex.quote("Jane Smith")
        + " --source-wrong --note "
        + shlex.quote(note)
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