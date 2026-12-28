# hotdocs-criterion: sha256:452b5850b694ad4c55f80ce81e6efe79a68e2d100de89338c26ec24b9e7d50a1
import hashlib
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-28T10:00:00Z"

USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE]) "
    "[--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] | "
    "factpull correct --cell TABLE KEY COLUMN VALUE [--source-wrong] --note NOTE | "
    "factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE "
    "[--message ID] --note NOTE | factpull correct --withdraw CORRECTION_ID --note NOTE\n"
)

OB_QUOTE = "The Alder contract is 10,000."

OBS_COLUMNS = [
    "observation_id", "run_id", "claim_key", "source_id", "message_id", "kind",
    "entity_type", "entity_name", "attribute", "value", "stated_value",
    "correction_id", "quote", "claim_id",
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def x_target(quote=OB_QUOTE, entity_name="Alder"):
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": quote,
        "stated_value": "10,000",
        "entity_name": entity_name,
        "attribute": "value",
        "entity_type": None,
    }


def correction_record(target):
    actor = discrepancy_task.default_actor()
    return {
        "correction_id": correction_id(target, "source_wrong", "1000", actor),
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": actor,
        "note": "per invoice",
        "verb": "source_wrong",
        "target": target,
        "value": "1000",
    }


def run_record(run_id, pass_no):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.eml",
        "content_hash": "hb",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d" + str(pass_no),
        "started_at": "2026-12-20T10:00:00Z",
    }


def obs_row(observation_id, run_id, quote, x_id):
    return {
        "observation_id": observation_id,
        "run_id": run_id,
        "claim_key": "attribute|contract|alder|value",
        "source_id": "b.eml",
        "message_id": "m2",
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "value",
        "value": "1000",
        "stated_value": "10,000",
        "correction_id": x_id,
        "quote": quote,
        "claim_id": "c1",
    }


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read_corrections(w):
    path = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def make_workspace(tmp_path, corrections, with_r2=False):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[model]\nprovider = \"none\"\n\n[output]\ntarget = \"duckdb\"\nduckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    runs = [run_record("r1", 1)]
    if with_r2:
        runs.append(run_record("r2", 2))
    write_jsonl(str(ledger / "runs.jsonl"), runs)
    (w / ".factpull" / "state.json").write_text(json.dumps({"b.eml": "hb"}), encoding="utf-8")
    write_jsonl(str(ledger / "corrections.jsonl"), corrections)

    x_id = correction_record(x_target())["correction_id"]
    observations = [obs_row("ob", "r1", OB_QUOTE, x_id)]
    if with_r2:
        observations.append(obs_row("ob2", "r2", "Alder contract is 10,000", x_id))

    con = duckdb.connect(str(w / "factpull.duckdb"))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, pass_no INTEGER, "
            "output_digest VARCHAR, started_at VARCHAR)"
        )
        for r in runs:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [r["run_id"], r["kind"], r["source_id"], r["content_hash"], r["model"],
                 r["prompt_version"], r["pass_no"], r["output_digest"], r["started_at"]],
            )
        con.execute(
            "CREATE TABLE main.observation (" + ", ".join(c + " VARCHAR" for c in OBS_COLUMNS) + ")"
        )
        for o in observations:
            con.execute(
                "INSERT INTO main.observation VALUES (" + ", ".join("?" for _ in OBS_COLUMNS) + ")",
                [o[c] for c in OBS_COLUMNS],
            )
    finally:
        con.close()
    return str(w)


def test_already_recorded_then_replaced(tmp_path, capsys):
    x = correction_record(x_target())
    w = make_workspace(tmp_path, [x])

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Already recorded: " + x["correction_id"] + ".\n"
    assert len(read_corrections(w)) == 1

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", " 1,500 ", "--source-wrong", "--note", "amended", "--workspace", w],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_corrections(w)
    assert len(records) == 3
    assert records[0] == x
    withdrawn = records[1]
    assert withdrawn["action"] == "withdrawn"
    assert withdrawn["correction_id"] == x["correction_id"]
    corrected = records[2]
    assert corrected["action"] == "corrected"
    assert corrected["value"] == "1,500"
    assert corrected["target"] == x["target"]
    assert corrected["correction_id"] != x["correction_id"]


def test_two_quotes_of_one_message_are_one_statement(tmp_path, capsys):
    w = make_workspace(tmp_path, [], with_r2=True)

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", w],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_corrections(w)
    assert len(records) == 1
    assert records[0]["action"] == "corrected"
    assert records[0]["target"]["quote"] == OB_QUOTE


def test_other_target_about_one_statement_is_replaced(tmp_path, capsys):
    y = correction_record(x_target(quote="Alder: 10,000", entity_name="ALDER"))
    w = make_workspace(tmp_path, [y])

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", w],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_corrections(w)
    assert len(records) == 3
    assert records[0] == y
    assert records[1]["action"] == "withdrawn"
    assert records[1]["correction_id"] == y["correction_id"]
    assert records[2]["action"] == "corrected"
    assert records[2]["value"] == "1500"


@pytest.mark.parametrize(
    "argv",
    [
        ["correct", "--id", "ob", "  ", "--source-wrong", "--note", "x"],
        ["correct", "--id", "ob", "5", "--source-wrong", "--note", " "],
    ],
)
def test_blank_value_or_note_is_usage_error(tmp_path, capsys, argv):
    y = correction_record(x_target(quote="Alder: 10,000", entity_name="ALDER"))
    w = make_workspace(tmp_path, [y])
    path = os.path.join(w, ".factpull", "ledger", "corrections.jsonl")
    with open(path, "rb") as f:
        before = f.read()

    rc = discrepancy_task.main(argv + ["--workspace", w], now=NOW)
    out = capsys.readouterr()
    assert rc == 3
    assert out.err == USAGE
    assert out.out == ""
    with open(path, "rb") as f:
        assert f.read() == before