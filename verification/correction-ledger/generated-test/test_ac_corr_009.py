# hotdocs-criterion: sha256:9f3c65c2bf98c717840126c32b11942fb5fd019f76b4a2f050ef0ed9afd14698
import json
import shlex
from pathlib import Path

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _row(**given):
    row = {
        "observation_id": None,
        "run_id": None,
        "claim_key": None,
        "kind": None,
        "source_id": None,
        "message_id": None,
        "entity_type": None,
        "entity_name": None,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "quote": None,
        "location": None,
        "confidence": None,
        "stated_value": None,
        "correction_id": None,
        "entered_by": None,
    }
    row.update(given)
    return row


def test_ac_corr_009_command_quotes_value_and_note(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    runs = []
    for run_id, pass_no in (("r1", 1), ("r2", 2)):
        runs.append({
            "run_id": run_id,
            "kind": "extraction",
            "source_id": "b.eml",
            "content_hash": "hb",
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": "digest-" + run_id,
            "started_at": "2026-12-20T10:00:00Z",
        })
    _write_jsonl(d / "runs.jsonl", runs)

    correction = {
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
    _write_jsonl(d / correction_ledger.FILE, [correction])

    common = {
        "kind": "attribute",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": "Alder is owned by Bo.",
        "claim_key": "K",
        "entity_type": "contract",
    }
    c1 = _row(observation_id="c1", run_id="r1", entity_name="Alder", attribute="owner",
              value="Jane Smith", stated_value="Bo", correction_id="x1", **common)
    o2 = _row(observation_id="o2", run_id="r2", entity_name="Alder contract",
              attribute="owned_by", value="bo", **common)

    result = correction_ledger.uncovered(str(d), [c1, o2], {"b.eml": "hb"},
                                         repo_root=str(tmp_path))
    result = list(result)
    assert len(result) == 1

    expected = ("factpull correct --id o2 " + shlex.quote("Jane Smith")
                + " --source-wrong --note " + shlex.quote('she said "yes"'))
    command = field(result[0], "command")
    assert command == expected
    assert shlex.split(command) == [
        "factpull", "correct", "--id", "o2", "Jane Smith", "--source-wrong", "--note",
        'she said "yes"',
    ]