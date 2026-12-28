# hotdocs-criterion: sha256:c0d22d933cf3c799c47578381da65acf0b087294a279eb95eaec151c161b613c
import json
import os
from pathlib import Path

import duckdb

import discrepancy_task


NOW = "2026-12-27T00:00:00Z"

RUNS = [
    ("r1", "h10", 1, "2026-12-20T10:00:00Z"),
    ("r2", "h10", 2, "2026-12-20T10:00:00Z"),
    ("r3", "h12", 1, "2026-12-21T10:00:00Z"),
    ("r4", "h12", 2, "2026-12-21T10:00:00Z"),
]

FIRST_OBSERVATIONS = [
    ("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
    ("p2", "r2", "c2", "project", "alder", "Value", "10000", "worth 10,000"),
    ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000"),
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_workspace(tmp_path):
    w = tmp_path / "w"
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    lines = []
    for run_id, content_hash, pass_no, started_at in RUNS:
        record = {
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
        lines.append(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    (ledger / "runs.jsonl").write_text("".join(lines), encoding="utf-8")
    (w / ".factpull" / "state.json").write_text(json.dumps({"b.eml": "h10"}), encoding="utf-8")
    return w


def build_db(w, observations, *, with_correction_columns=False, discrepancy_tables=False):
    path = w / "factpull.duckdb"
    if path.exists():
        os.remove(path)
    con = duckdb.connect(str(path))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model VARCHAR, prompt_version VARCHAR, pass_no INTEGER, "
            "output_digest VARCHAR, started_at VARCHAR)"
        )
        for run_id, content_hash, pass_no, started_at in RUNS:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [run_id, "extraction", "b.eml", content_hash, "m", "p", pass_no, "d-" + run_id, started_at],
            )
        con.execute("CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)")
        con.execute("INSERT INTO main.message VALUES (?, ?, ?)", ["m2", "bo", "2026-01-07"])
        cols = (
            "observation_id VARCHAR, run_id VARCHAR, claim_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, claim_key VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, quote VARCHAR, location VARCHAR"
        )
        if with_correction_columns:
            cols += ", stated_value VARCHAR, correction_id VARCHAR"
        con.execute("CREATE TABLE main.observation (" + cols + ")")
        for row in observations:
            oid, run_id, claim_id, etype, ename, attr, value, quote = row[:8]
            params = [oid, run_id, claim_id, "attribute", "b.eml", "m2", "K", etype, ename, attr, value, quote, None]
            if with_correction_columns:
                params += [row[8], row[9]]
            con.execute(
                "INSERT INTO main.observation VALUES (" + ", ".join(["?"] * len(params)) + ")",
                params,
            )
        if discrepancy_tables:
            con.execute(
                "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
                "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
                "opened_at TIMESTAMPTZ)"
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


def read_corrections(w):
    path = w / ".factpull" / "ledger" / "corrections.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


EXPECTED_TARGET = {
    "kind": "statement",
    "source_id": "b.eml",
    "message_id": "m2",
    "quote": "worth 10,000",
    "stated_value": "10,000",
    "entity_name": "Alder",
    "attribute": "value",
    "entity_type": None,
}


def correct_alder(w):
    return discrepancy_task.main(
        ["correct", "Alder", "value", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)],
        now=NOW,
    )


def test_one_statement_read_by_two_passes(tmp_path, capsys):
    w = make_workspace(tmp_path)
    build_db(w, FIRST_OBSERVATIONS)
    rc = correct_alder(w)
    capsys.readouterr()
    assert rc == 0
    records = read_corrections(w)
    assert len(records) == 1
    assert records[0]["action"] == "corrected"
    assert records[0]["target"] == EXPECTED_TARGET


def test_two_types_in_one_pass_are_two_statements(tmp_path, capsys):
    w = make_workspace(tmp_path)
    observations = [
        ("p1", "r1", "c1", "contract", "Alder", "value", "10,000", "worth 10,000"),
        ("p2", "r2", "c2", "contract", "alder", "Value", "10000", "worth 10,000"),
        ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000"),
        ("p3", "r1", "c3", "person", "Alder", "value", "10,000", "worth 10,000"),
    ]
    build_db(w, observations)
    rc = correct_alder(w)
    out = capsys.readouterr().out
    assert rc == 1
    assert read_corrections(w) == []
    lines = out.rstrip("\n").split("\n")
    assert lines == [
        'p1  b.eml  bo  2026-01-07  "worth 10,000"  = 10,000',
        'p3  b.eml  bo  2026-01-07  "worth 10,000"  = 10,000',
        "Name one: factpull correct --id p1 ...",
    ]

    rc = discrepancy_task.main(
        ["correct", "--id", "p3", "1000", "--source-wrong", "--note", "x", "--workspace", str(w)],
        now=NOW,
    )
    capsys.readouterr()
    assert rc == 0
    records = read_corrections(w)
    assert len(records) == 1
    assert records[0]["target"]["entity_type"] == "person"


def test_uncovered_reading_is_listed(tmp_path, capsys):
    w = make_workspace(tmp_path)
    build_db(w, FIRST_OBSERVATIONS)
    rc = correct_alder(w)
    capsys.readouterr()
    assert rc == 0
    records = read_corrections(w)
    assert len(records) == 1
    cid = records[0]["correction_id"]

    observations = [
        ("p1", "r1", "c1", "contract", "Alder", "value", "1000", "worth 10,000", "10,000", cid),
        ("p2", "r2", "c2", "project", "alder", "Value", "1000", "worth 10,000", "10,000", cid),
        ("q1", "r3", "c1", "contract", "Alder", "value", "12,000", "worth 12,000", None, None),
        ("p4", "r2", "c4", "contract", "Alder contract", "contract_value", "10,000", "worth 10,000", None, None),
    ]
    build_db(w, observations, with_correction_columns=True, discrepancy_tables=True)
    rc = discrepancy_task.main(["discrepancies", "--workspace", str(w)], now=NOW)
    out = capsys.readouterr().out
    assert rc == 0
    lines = out.rstrip("\n").split("\n")
    assert cid + '/p4  uncovered_reading  open  contract "Alder contract" contract_value' in lines
    check_lines = [line for line in lines if line.strip().startswith("check:")]
    assert any('factpull correct --id p4 1000 --source-wrong --note "x"' in line for line in check_lines)
    assert lines[-1] == "1 discrepancy"