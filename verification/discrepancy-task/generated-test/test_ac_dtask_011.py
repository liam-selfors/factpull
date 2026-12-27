# hotdocs-criterion: sha256:33ac92b5935a58f7b0dc5c55c3436d72a8698bc01bc4f7f183b3da0e68d4471b
import hashlib
import json

import duckdb

import discrepancy_task


USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE] | "
    "--cell TABLE KEY COLUMN [VALUE]) [--source-wrong | --misread | --not-a-fact] --note NOTE "
    "[--actor ACTOR] [--workspace DIR] | factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE "
    "--source SOURCE --quote QUOTE [--message ID] --note NOTE | factpull correct --withdraw "
    "CORRECTION_ID --note NOTE\n"
)

NOW = "2026-12-27T10:00:00Z"
QUOTE = "The Alder contract is 10,000."
CLAIM_KEY = "attribute|contract|alder|value"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        "output_digest": "d" + str(pass_no),
        "started_at": "2026-12-20T10:00:00Z",
    }


def write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def build(tmp_path, corrections, with_r2=False):
    w = tmp_path / "w"
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "state.json").write_text(json.dumps({"b.eml": "hb"}), encoding="utf-8")
    runs = [run_record("r1", 1)]
    if with_r2:
        runs.append(run_record("r2", 2))
    write_jsonl(ledger / "runs.jsonl", runs)
    write_jsonl(ledger / "corrections.jsonl", corrections)

    x_cid = correction_record(statement_target())["correction_id"]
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
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, attribute VARCHAR, value VARCHAR, stated_value VARCHAR, "
            "correction_id VARCHAR, quote VARCHAR, claim_id VARCHAR)"
        )
        obs = [("ob", "r1", QUOTE)]
        if with_r2:
            obs.append(("ob2", "r2", "Alder contract is 10,000"))
        for oid, rid, quote in obs:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [oid, rid, CLAIM_KEY, "b.eml", "m2", "attribute", "contract", "Alder", "value",
                 "1000", "10,000", x_cid, quote, "c1"],
            )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support INTEGER, runs INTEGER)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [CLAIM_KEY, "attribute", "contract", "Alder", "value", None, "1000", 1, 1],
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, entity_type VARCHAR, entity_name VARCHAR, subject VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMP, support INTEGER, runs INTEGER)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
    finally:
        con.close()
    return w, ledger / "corrections.jsonl"


def test_already_recorded_then_replaced(tmp_path, capsys):
    x = correction_record(statement_target())
    w, cpath = build(tmp_path, [x])
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", str(w)],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Already recorded: " + x["correction_id"] + ".\n"
    assert len(read_jsonl(cpath)) == 1

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", " 1,500 ", "--source-wrong", "--note", "amended", "--workspace", str(w)],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_jsonl(cpath)
    assert len(records) == 3
    assert records[0] == x
    withdrawn, corrected = records[1], records[2]
    assert withdrawn["action"] == "withdrawn"
    assert withdrawn["correction_id"] == x["correction_id"]
    assert corrected["action"] == "corrected"
    assert corrected["value"] == "1,500"
    assert corrected["verb"] == "source_wrong"
    assert corrected["target"] == x["target"]


def test_two_quotes_of_one_message_are_one_statement(tmp_path, capsys):
    w, cpath = build(tmp_path, [], with_r2=True)
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice", "--workspace", str(w)],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    records = read_jsonl(cpath)
    assert len(records) == 1
    assert records[0]["action"] == "corrected"
    assert records[0]["target"]["quote"] == QUOTE


def test_id_replaces_correction_about_one_statement(tmp_path, capsys):
    y = correction_record(statement_target(quote="Alder: 10,000", entity_name="ALDER"))
    w, cpath = build(tmp_path, [y])
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended", "--workspace", str(w)],
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_jsonl(cpath)
    assert len(records) == 3
    assert records[0] == y
    assert records[1]["action"] == "withdrawn"
    assert records[1]["correction_id"] == y["correction_id"]
    assert records[2]["action"] == "corrected"
    assert records[2]["correction_id"] != y["correction_id"]


def test_blank_value_or_note_is_usage_error(tmp_path, capsys):
    x = correction_record(statement_target())
    w, cpath = build(tmp_path, [x])
    before = cpath.read_bytes()
    for argv in (
        ["correct", "--id", "ob", "  ", "--source-wrong", "--note", "x", "--workspace", str(w)],
        ["correct", "--id", "ob", "5", "--source-wrong", "--note", " ", "--workspace", str(w)],
    ):
        capsys.readouterr()
        rc = discrepancy_task.main(argv, now=NOW)
        out = capsys.readouterr()
        assert rc == 3
        assert out.err == USAGE
        assert out.out == ""
        assert cpath.read_bytes() == before