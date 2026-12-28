# hotdocs-criterion: sha256:5e9eb9ccf2800032197b9957e21b0a485b51e4147db59bdb4f1dcb48ad463a8c
import hashlib
import json
import os

import pytest

import discrepancy_task

duckdb = pytest.importorskip("duckdb")

NOW = "2026-12-27T10:00:00Z"

USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)

QUOTE = "The Alder contract is 10,000."


def correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def statement_target(quote=QUOTE, entity_name="Alder"):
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
        "output_digest": "d-" + run_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


def obs_row(observation_id, run_id, quote, corr_id):
    return (
        observation_id, run_id, "attribute|contract|alder|value", "b.eml", "m2", "attribute",
        "contract", "Alder", "value", "1000", "10,000", corr_id, quote, "c1",
    )


def make_workspace(tmp_path, name, corrections, two_runs=False):
    w = tmp_path / name
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "state.json").write_text(json.dumps({"b.eml": "hb"}), encoding="utf-8")
    runs = [run_record("r1", 1)]
    if two_runs:
        runs.append(run_record("r2", 2))
    with open(ledger / "runs.jsonl", "w", encoding="utf-8") as f:
        for r in runs:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    with open(ledger / "corrections.jsonl", "w", encoding="utf-8") as f:
        for r in corrections:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")

    corr_id = corrections[0]["correction_id"] if corrections else correction_record(statement_target())["correction_id"]
    db = str(w / "factpull.duckdb")
    con = duckdb.connect(db)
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
        "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
        "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
        "attribute VARCHAR, value VARCHAR, stated_value VARCHAR, correction_id VARCHAR, quote VARCHAR, "
        "claim_id VARCHAR)"
    )
    rows = [obs_row("ob", "r1", QUOTE, corr_id)]
    if two_runs:
        rows.append(obs_row("ob2", "r2", "Alder contract is 10,000", corr_id))
    for row in rows:
        con.execute("INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(row))
    con.close()
    return w


def read_corrections(w):
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def no_ask(question):
    raise AssertionError("ask must not be called when a verb is given")


def test_already_recorded_then_replaced(tmp_path, capsys):
    x = correction_record(statement_target())
    w = make_workspace(tmp_path, "w1", [x])

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", str(w)],
        now=NOW, ask=no_ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Already recorded: " + x["correction_id"] + ".\n"
    assert len(read_corrections(w)) == 1

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", " 1,500 ", "--source-wrong", "--note", "amended", "--workspace", str(w)],
        now=NOW, ask=no_ask,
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
    assert corrected["verb"] == "source_wrong"
    assert corrected["target"] == x["target"]
    assert corrected["correction_id"] != x["correction_id"]


def test_two_quotes_of_one_message_are_one_statement(tmp_path, capsys):
    w = make_workspace(tmp_path, "w2", [], two_runs=True)

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", str(w)],
        now=NOW, ask=no_ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err + out.out
    records = read_corrections(w)
    assert len(records) == 1
    assert records[0]["action"] == "corrected"
    assert records[0]["target"]["quote"] == QUOTE


def test_by_id_replaces_correction_about_one_statement(tmp_path, capsys):
    y = correction_record(statement_target(quote="Alder: 10,000", entity_name="ALDER"))
    w = make_workspace(tmp_path, "w3", [y])

    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", str(w)],
        now=NOW, ask=no_ask,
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
    x = correction_record(statement_target())
    w = make_workspace(tmp_path, "w4", [x])
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    before = path.read_bytes()

    rc = discrepancy_task.main(argv + ["--workspace", str(w)], now=NOW, ask=no_ask)
    out = capsys.readouterr()
    assert rc == 3
    assert out.err == USAGE
    assert path.read_bytes() == before
    assert not os.path.exists(w / ".factpull" / "ledger" / "audit.jsonl") or \
        (w / ".factpull" / "ledger" / "audit.jsonl").read_text(encoding="utf-8").strip() == ""