# hotdocs-criterion: sha256:f8593ee6d4421cbea37643dc05bfa01c4ec0be0f6a262f3821ed13034e8e5ddb
import json
import os

import duckdb
import pytest

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("data.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "data.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ["k1", "attribute", "project", "Lighthouse", "budget", None, "48000", 3, 2],
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            [
                "d1",
                "value_conflict",
                "k1",
                "open",
                "$48000 / 47000",
                "m.mbox",
                "Values differ.",
                "2026-12-20 10:00:00+00",
            ],
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3), "
            "entered_by VARCHAR)"
        )
        rows = [
            ["o1", "m.mbox", "<m1>", "chars 0-40", "The budget is $48,000.", 0.9, None],
            ["o2", "m.mbox", "<m1>", "chars 0-40", "The budget is $48,000.", 0.8, None],
            ["o3", "m.mbox", "<m2>", "chars 50-70", "It is $48,000.", 0.9, None],
            ["o4", "m.mbox", "<m1>", None, "The budget is $48,000.", 1.0, "person:ann"],
        ]
        for row in rows:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)), ?)",
                row,
            )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        for oid in ["o1", "o2", "o3", "o4"]:
            con.execute("INSERT INTO main.discrepancy_observation VALUES (?, ?)", ["d1", oid])
    finally:
        con.close()
    assert not os.path.exists(str(w / ".factpull" / "ledger"))
    return str(w)


def test_ac_dtask_017_evidence_dedup_keeps_person_entered(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    capsys.readouterr()
    rc = discrepancy_task.main(
        ["discrepancies", "--workspace", w], repo_root=str(repo_root)
    )
    out, err = capsys.readouterr()
    expected = (
        'd1  value_conflict  open  project "Lighthouse" budget\n'
        "  values: $48000 / 47000\n"
        "  check: Values differ.\n"
        '  evidence: m.mbox [message <m1>]: "The budget is $48,000."\n'
        '  evidence: m.mbox [message <m2>]: "It is $48,000."\n'
        '  evidence: m.mbox [message <m1>]: "The budget is $48,000."  (entered by person:ann)\n'
        "1 discrepancy\n"
    )
    assert rc == 0
    assert err == ""
    assert out == expected

    rc = discrepancy_task.main(
        ["discrepancies", "--json", "--workspace", w], repo_root=str(repo_root)
    )
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    items = json.loads(out)
    assert len(items) == 1
    evidence = field(items[0], "evidence")
    assert len(evidence) == 3
    assert [field(e, "observation_id") for e in evidence] == ["o1", "o3", "o4"]
    assert [field(e, "entered_by") for e in evidence] == [None, None, "person:ann"]