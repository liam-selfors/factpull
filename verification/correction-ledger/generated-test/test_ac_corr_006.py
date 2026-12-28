# hotdocs-criterion: sha256:877ccd87bdcc7e2f585debd7b8106f17cd8b83c01e2abeaaf43c06a8d3ca2c16
import json
import os

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


COLUMNS = [
    "observation_id", "run_id", "claim_key", "kind", "entity_type", "entity_name",
    "attribute", "value", "value_type", "target_type", "target_name", "relation",
    "source_id", "location", "quote", "confidence", "message_id", "stated_value",
    "correction_id", "entered_by",
]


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


def run(run_id, content_hash, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.eml",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d-" + run_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


def record_c(verb="source_wrong", value="1000", action="corrected", at="2026-12-26T10:00:00Z"):
    return {
        "correction_id": "x1",
        "action": action,
        "actor": "person:liam",
        "at": at,
        "note": "per invoice",
        "verb": verb,
        "value": value,
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "Alder is 10,000.",
            "entity_name": "Alder",
            "attribute": "value",
            "stated_value": "10,000",
            "entity_type": None,
        },
    }


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")


def make_dir(tmp_path, name, corrections):
    d = tmp_path / name
    os.makedirs(d, exist_ok=True)
    write_jsonl(d / "runs.jsonl", [run("rb1", "hb", 1), run("rb2", "hb", 2), run("rbx", "hx", 1)])
    write_jsonl(d / "corrections.jsonl", corrections)
    return str(d)


def base_rows():
    c1 = row(observation_id="c1", run_id="rb1", entity_type="contract", entity_name="Alder",
             attribute="value", value="1000", stated_value="10,000", correction_id="x1")
    common = dict(entity_type="contract", entity_name="Alder contract", attribute="contract_value",
                  value="10,000")
    o2 = row(observation_id="o2", run_id="rb2", **common)
    o3 = row(observation_id="o3", run_id="rb2", **dict(common, claim_key="K2"))
    o3["claim_key"] = "K2"
    o4 = row(observation_id="o4", run_id="rb2", **dict(common, value="7"))
    ox = row(observation_id="ox", run_id="rbx", **common)
    return [c1, o2, o3, o4, ox]


def expected(obs_id, value="10,000"):
    command = 'factpull correct --id ' + obs_id + ' 1000 --source-wrong --note "per invoice"'
    return {
        "correction_id": "x1",
        "observation_id": obs_id,
        "source_id": "b.eml",
        "entity_type": "contract",
        "entity_name": "Alder contract",
        "attribute": "contract_value",
        "value": value,
        "message": "correction x1 doesn't cover it: another reading in the same message states "
                   + value + ': contract "Alder contract" contract_value. Run: ' + command,
        "command": command,
    }


KEYS = ["correction_id", "observation_id", "source_id", "entity_type", "entity_name",
        "attribute", "value", "message", "command"]


def as_dict(item):
    return {k: field(item, k) for k in KEYS}


def test_uncovered_same_message_readings(tmp_path):
    d = make_dir(tmp_path, "a", [record_c()])
    rows = base_rows()
    result = correction_ledger.uncovered(d, rows, {"b.eml": "hb"})
    assert [as_dict(x) for x in result] == [expected("o2"), expected("o3")]


def test_uncovered_claim_key_with_other_quote(tmp_path):
    d = make_dir(tmp_path, "b", [record_c()])
    rows = base_rows()
    o5 = row(observation_id="o5", run_id="rb2", entity_type="contract", entity_name="Alder contract",
             attribute="contract_value", value="10000", quote="Alder contract: 10000")
    rows.insert(4, o5)  # after o4
    result = correction_ledger.uncovered(d, rows, {"b.eml": "hb"})
    assert [as_dict(x) for x in result] == [expected("o2"), expected("o3"), expected("o5", "10000")]


def test_uncovered_withdrawn_gives_nothing(tmp_path):
    d = make_dir(tmp_path, "c", [record_c(), record_c(action="withdrawn", at="2026-12-27T10:00:00Z")])
    result = correction_ledger.uncovered(d, base_rows(), {"b.eml": "hb"})
    assert list(result) == []


def test_uncovered_not_a_fact_command(tmp_path):
    d = make_dir(tmp_path, "e", [record_c(verb="not_a_fact", value=None)])
    result = correction_ledger.uncovered(d, base_rows(), {"b.eml": "hb"})
    assert len(result) == 2
    first = result[0]
    cmd = 'factpull correct --id o2 --not-a-fact --note "per invoice"'
    assert field(first, "observation_id") == "o2"
    assert field(first, "command") == cmd
    assert field(first, "message") == (
        "correction x1 doesn't cover it: another reading in the same message states 10,000: "
        'contract "Alder contract" contract_value. Run: ' + cmd
    )