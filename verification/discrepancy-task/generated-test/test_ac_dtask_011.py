# hotdocs-criterion: sha256:85f9392fc546bb0cac634bd819c4046d82d325052c3c527ce2161561d4f4c99d
import hashlib
import json
import os
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-28T10:00:00Z"

USAGE = (
    "factpull: usage: factpull correct (NAME ATTRIBUTE [VALUE] | --id OBSERVATION_ID [VALUE]) "
    "[--source-wrong | --misread | --not-a-fact] --note NOTE [--actor ACTOR] [--workspace DIR] | "
    "factpull correct --cell TABLE KEY COLUMN VALUE [--source-wrong] --note NOTE | "
    "factpull correct --missing NAME ATTRIBUTE VALUE --type TYPE --source SOURCE --quote QUOTE "
    "[--message ID] --note NOTE | "
    "factpull correct --withdraw CORRECTION_ID --note NOTE\n"
)

QUOTE = "The Alder contract is 10,000."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    parents = Path(discrepancy_task.__file__).resolve().parents
    for p in parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


REPO_ROOT = _repo_root()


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
        "value": "1000",
        "target": target,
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


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path):
    out = []
    if not path.exists():
        return out
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def build_workspace(root, corrections, with_r2=False, ob_correction_id=None):
    w = root
    w.mkdir(parents=True, exist_ok=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    fp = w / ".factpull"
    ledger = fp / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    runs = [run_record("r1", 1)]
    if with_r2:
        runs.append(run_record("r2", 2))
    write_jsonl(ledger / "runs.jsonl", runs)
    (fp / "state.json").write_text(json.dumps({"b.eml": "hb"}), encoding="utf-8")
    write_jsonl(ledger / "corrections.jsonl", corrections)

    con = duckdb.connect(str(w / "factpull.duckdb"))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, pass_no INTEGER, "
            "output_digest VARCHAR, started_at TIMESTAMP)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, stated_value VARCHAR, correction_id VARCHAR, quote VARCHAR, "
            "claim_id VARCHAR)"
        )
        for r in runs:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [r["run_id"], r["kind"], r["source_id"], r["content_hash"], r["model"],
                 r["prompt_version"], r["pass_no"], r["output_digest"], "2026-12-20 10:00:00"],
            )
        obs = [("ob", "r1", QUOTE)]
        if with_r2:
            obs.append(("ob2", "r2", "Alder contract is 10,000"))
        for oid, rid, quote in obs:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [oid, rid, "attribute|contract|alder|value", "b.eml", "m2", "attribute", "contract",
                 "Alder", "value", "1000", "10,000", ob_correction_id, quote, "c1"],
            )
    finally:
        con.close()
    return w


def call(argv):
    return discrepancy_task.main(argv, repo_root=REPO_ROOT, now=NOW)


def test_correct_same_statement_already_recorded_then_replaced(tmp_path, capsys):
    x = correction_record(statement_target())
    w = build_workspace(tmp_path / "w", [x], ob_correction_id=x["correction_id"])
    cpath = w / ".factpull" / "ledger" / "corrections.jsonl"

    rc = call(["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice",
               "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out == "Already recorded: " + x["correction_id"] + ".\n"
    assert len(read_jsonl(cpath)) == 1

    rc = call(["correct", "Alder", "value", " 1,500 ", "--source-wrong", "--note", "amended",
               "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_jsonl(cpath)
    assert len(records) == 3
    assert records[0] == x
    assert records[1]["action"] == "withdrawn"
    assert records[1]["correction_id"] == x["correction_id"]
    assert records[2]["action"] == "corrected"
    assert records[2]["verb"] == "source_wrong"
    assert records[2]["value"] == "1,500"
    assert records[2]["target"] == x["target"]
    assert records[2]["correction_id"] != x["correction_id"]


def test_two_quotes_of_one_message_are_one_statement(tmp_path, capsys):
    x = correction_record(statement_target())
    w = build_workspace(tmp_path / "w", [], with_r2=True, ob_correction_id=x["correction_id"])
    cpath = w / ".factpull" / "ledger" / "corrections.jsonl"

    rc = call(["correct", "Alder", "value", "1000", "--source-wrong", "--note", "per invoice",
               "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_jsonl(cpath)
    assert len(records) == 1
    assert records[0]["action"] == "corrected"
    assert records[0]["target"]["quote"] == QUOTE


def test_id_replaces_correction_about_one_statement(tmp_path, capsys):
    x = correction_record(statement_target())
    y = correction_record(statement_target(quote="Alder: 10,000", entity_name="ALDER"))
    w = build_workspace(tmp_path / "w", [y], ob_correction_id=x["correction_id"])
    cpath = w / ".factpull" / "ledger" / "corrections.jsonl"

    rc = call(["correct", "--id", "ob", "1500", "--source-wrong", "--note", "amended",
               "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.err
    records = read_jsonl(cpath)
    assert len(records) == 3
    assert records[0] == y
    assert records[1]["action"] == "withdrawn"
    assert records[1]["correction_id"] == y["correction_id"]
    assert records[2]["action"] == "corrected"
    assert records[2]["value"] == "1500"
    assert records[2]["verb"] == "source_wrong"


@pytest.mark.parametrize("argv_tail", [
    ["correct", "--id", "ob", "  ", "--source-wrong", "--note", "x"],
    ["correct", "--id", "ob", "5", "--source-wrong", "--note", " "],
])
def test_blank_value_or_note_is_usage_error(tmp_path, capsys, argv_tail):
    x = correction_record(statement_target())
    w = build_workspace(tmp_path / "w", [x], ob_correction_id=x["correction_id"])
    cpath = w / ".factpull" / "ledger" / "corrections.jsonl"
    before = cpath.read_bytes()
    audit = w / ".factpull" / "ledger" / "audit.jsonl"
    audit_before = audit.read_bytes() if audit.exists() else None

    rc = call(argv_tail + ["--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 3
    assert out.err == USAGE
    assert out.out == ""
    assert cpath.read_bytes() == before
    audit_after = audit.read_bytes() if audit.exists() else None
    assert audit_after == audit_before