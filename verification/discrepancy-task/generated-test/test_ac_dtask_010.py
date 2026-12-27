# hotdocs-criterion: sha256:1baa97cb09ce69b885a465b565ec334066be3e1a3ef2b9e94cbba0a46c175216
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-27T12:00:00Z"

RUNS = [
    ("r1", "h10", 1, "2026-12-20T10:00:00Z"),
    ("r2", "h10", 2, "2026-12-20T10:00:00Z"),
    ("r3", "h12", 1, "2026-12-21T10:00:00Z"),
    ("r4", "h12", 2, "2026-12-21T10:00:00Z"),
]

BASE_OBS = [
    ("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
    ("p2", "r2", "c2", "project", "alder", "Value", "10000", "worth 10,000"),
    ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000"),
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def no_ask(question):
    raise AssertionError("ask must not be called when a verb is given: " + repr(question))


def run_record(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extraction",
        "source_id": "b.eml",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def make_workspace(w):
    ledger = w / ".factpull" / "ledger"
    os.makedirs(str(ledger))
    (w / "factpull.toml").write_text("", encoding="utf-8")
    text = "".join(
        json.dumps(run_record(*r), ensure_ascii=False, sort_keys=True) + "\n" for r in RUNS
    )
    (ledger / "runs.jsonl").write_text(text, encoding="utf-8")
    (w / ".factpull" / "state.json").write_text(json.dumps({"b.eml": "h10"}), encoding="utf-8")
    return ledger


def build_db(path, observations, correction_cols=None):
    """observations: list of 8-tuples; correction_cols: dict obs_id -> (value, stated_value, correction_id)."""
    if os.path.exists(str(path)):
        os.remove(str(path))
    con = duckdb.connect(str(path))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, pass_no INTEGER, "
            "output_digest VARCHAR, started_at VARCHAR)"
        )
        for r in RUNS:
            rec = run_record(*r)
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [rec["run_id"], rec["kind"], rec["source_id"], rec["content_hash"], rec["model"],
                 rec["prompt_version"], rec["pass_no"], rec["output_digest"], rec["started_at"]],
            )
        con.execute("CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
        con.execute("INSERT INTO main.message VALUES (?, ?, ?)", ["m2", "bo", "2026-01-07"])

        cols = (
            "observation_id VARCHAR, run_id VARCHAR, claim_id VARCHAR, claim_key VARCHAR, "
            "kind VARCHAR, source_id VARCHAR, message_id VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, attribute VARCHAR, value VARCHAR, quote VARCHAR, "
            "location VARCHAR, confidence DOUBLE"
        )
        if correction_cols is not None:
            cols += ", stated_value VARCHAR, correction_id VARCHAR"
        con.execute("CREATE TABLE main.observation (" + cols + ")")
        for (oid, rid, cid, etype, ename, attr, value, quote) in observations:
            row = [oid, rid, cid, "K", "attribute", "b.eml", "m2", etype, ename, attr, value,
                   quote, None, 0.9]
            if correction_cols is not None:
                if oid in correction_cols:
                    new_value, stated, corr = correction_cols[oid]
                    row[10] = new_value
                    row += [stated, corr]
                else:
                    row += [None, None]
            placeholders = ", ".join("?" for _ in row)
            con.execute("INSERT INTO main.observation VALUES (" + placeholders + ")", row)

        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, observation_ids VARCHAR, source_ids VARCHAR, "
            "suggested_check VARCHAR, opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support INTEGER, runs INTEGER, first_seen TIMESTAMPTZ, last_seen TIMESTAMPTZ, "
            "entered INTEGER)"
        )
    finally:
        con.close()


def read_corrections(ledger):
    path = ledger / "corrections.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_ac_dtask_010_one_statement_read_by_two_passes_then_uncovered_reading(tmp_path, capsys):
    w = tmp_path / "w"
    w.mkdir()
    ledger = make_workspace(w)
    db = w / "factpull.duckdb"
    build_db(db, BASE_OBS)

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)],
        now=NOW, ask=no_ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out
    records = read_corrections(ledger)
    assert len(records) == 1
    rec = records[0]
    assert rec["action"] == "corrected"
    assert rec["verb"] == "source_wrong"
    assert rec["value"] == "1000"
    assert rec["target"] == {
        "kind": "statement", "source_id": "b.eml", "message_id": "m2", "quote": "worth 10,000",
        "stated_value": "10,000", "entity_name": "Alder", "attribute": "value", "entity_type": None,
    }
    cid = rec["correction_id"]

    # Third scenario: the first database as a build leaves it, plus p4.
    obs = list(BASE_OBS) + [
        ("p4", "r2", "c4", "contract", "Alder contract", "contract_value", "10,000", "worth 10,000"),
    ]
    build_db(db, obs, correction_cols={"p1": ("1000", "10,000", cid), "p2": ("1000", "10,000", cid)})

    rc = discrepancy_task.main(["discrepancies", "--workspace", str(w)], now=NOW, ask=no_ask)
    out = capsys.readouterr()
    assert rc == 0, out
    lines = [line for line in out.out.splitlines() if line.strip()]
    expected_first = cid + "/p4  uncovered_reading  open  contract \"Alder contract\" contract_value"
    assert expected_first in lines, out.out
    want = "factpull correct --id p4 1000 --source-wrong --note \"x\""
    assert any(line.strip().startswith("check:") and want in line for line in lines), out.out
    assert lines[-1] == "1 discrepancy", out.out


def test_ac_dtask_010_split_by_entity_type(tmp_path, capsys):
    w = tmp_path / "w"
    w.mkdir()
    ledger = make_workspace(w)
    db = w / "factpull.duckdb"
    obs = [
        ("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
        ("p2", "r2", "c2", "contract", "alder", "Value", "10000", "worth 10,000"),
        ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000"),
        ("p3", "r1", "c3", "person", "Alder", "value", "10,000", "worth 10,000"),
    ]
    build_db(db, obs)

    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)],
        now=NOW, ask=no_ask,
    )
    out = capsys.readouterr()
    assert rc == 1, out
    assert read_corrections(ledger) == []
    lines = [line for line in out.out.splitlines() if line.strip()]
    assert len(lines) == 3, out.out
    assert lines[0].startswith("p1  "), out.out
    assert lines[1].startswith("p3  "), out.out
    assert lines[2].startswith("Name one: factpull correct --id p1 ..."), out.out

    rc = discrepancy_task.main(
        ["correct", "--id", "p3", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)],
        now=NOW, ask=no_ask,
    )
    out = capsys.readouterr()
    assert rc == 0, out
    records = read_corrections(ledger)
    corrected = [r for r in records if r["action"] == "corrected"]
    assert len(corrected) == 1
    assert corrected[0]["target"]["entity_type"] == "person"