# hotdocs-criterion: sha256:1885a7a8412a8a2a09e3bff6c8e0c13111e663e87a13b46ac3d39bbb57de428f
import json
import os

import correction_ledger


KEYS = ["correction_id", "observation_id", "source_id", "entity_type", "entity_name",
        "attribute", "value", "message", "command"]

COLUMNS = ["observation_id", "run_id", "claim_key", "kind", "source_id", "message_id",
           "quote", "entity_type", "entity_name", "attribute", "value", "stated_value",
           "correction_id"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def run(run_id, content_hash, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.eml",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": None,
        "started_at": "2026-12-20T10:00:00Z",
    }


def correction(verb="source_wrong", value="1000", action="corrected", at="2026-12-26T10:00:00Z"):
    return {
        "correction_id": "x1",
        "at": at,
        "action": action,
        "actor": "person:liam",
        "note": "per invoice",
        "verb": verb,
        "value": value,
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "Alder is 10,000.",
            "stated_value": "10,000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }


def make_dir(tmp_path, name, corrections):
    d = tmp_path / name
    d.mkdir()
    write_jsonl(str(d / "runs.jsonl"), [run("rb1", "hb", 1), run("rb2", "hb", 2), run("rbx", "hx", 1)])
    write_jsonl(str(d / correction_ledger.FILE), corrections)
    return str(d)


def row(**given):
    r = {c: None for c in COLUMNS}
    r.update({
        "kind": "attribute",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": "Alder is 10,000.",
        "claim_key": "K",
    })
    r.update(given)
    return r


def base_rows():
    c1 = row(observation_id="c1", run_id="rb1", entity_type="contract", entity_name="Alder",
             attribute="value", value="1000", stated_value="10,000", correction_id="x1")
    o2 = row(observation_id="o2", run_id="rb2", entity_type="contract", entity_name="Alder contract",
             attribute="contract_value", value="10,000")
    o3 = dict(o2, observation_id="o3", claim_key="K2")
    o4 = dict(o2, observation_id="o4", value="7")
    ox = dict(o2, observation_id="ox", run_id="rbx")
    return [c1, o2, o3, o4, ox]


def expected(obs_id, value):
    command = "factpull correct --id " + obs_id + ' 1000 --source-wrong --note "per invoice"'
    return {
        "correction_id": "x1",
        "observation_id": obs_id,
        "source_id": "b.eml",
        "entity_type": "contract",
        "entity_name": "Alder contract",
        "attribute": "contract_value",
        "value": value,
        "message": ("correction x1 doesn't cover another reading of the same sentence: "
                    'contract "Alder contract" contract_value ' + value + ". Run: " + command),
        "command": command,
    }


def as_dict(item):
    return {k: field(item, k) for k in KEYS}


def test_uncovered_single_reading(tmp_path):
    d = make_dir(tmp_path, "one", [correction()])
    rows = base_rows()
    before = json.dumps(rows, sort_keys=True)
    result = correction_ledger.uncovered(d, rows, {"b.eml": "hb"})
    assert len(result) == 1
    assert as_dict(result[0]) == expected("o2", "10,000")
    assert json.dumps(rows, sort_keys=True) == before


def test_uncovered_other_quote_same_message(tmp_path):
    d = make_dir(tmp_path, "two", [correction()])
    rows = base_rows()
    o2 = rows[1]
    o5 = dict(o2, observation_id="o5", quote="Alder contract: 10000", value="10000")
    rows.insert(4, o5)  # after o4
    result = correction_ledger.uncovered(d, rows, {"b.eml": "hb"})
    assert len(result) == 2
    assert as_dict(result[0]) == expected("o2", "10,000")
    assert as_dict(result[1]) == expected("o5", "10000")


def test_uncovered_withdrawn(tmp_path):
    d = make_dir(tmp_path, "withdrawn", [
        correction(),
        correction(action="withdrawn", at="2026-12-27T10:00:00Z"),
    ])
    result = correction_ledger.uncovered(d, base_rows(), {"b.eml": "hb"})
    assert list(result) == []


def test_uncovered_not_a_fact_command(tmp_path):
    d = make_dir(tmp_path, "naf", [correction(verb="not_a_fact", value=None)])
    result = correction_ledger.uncovered(d, base_rows(), {"b.eml": "hb"})
    assert len(result) == 1
    assert field(result[0], "observation_id") == "o2"
    assert field(result[0], "command") == 'factpull correct --id o2 --not-a-fact --note "per invoice"'