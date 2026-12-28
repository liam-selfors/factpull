# hotdocs-criterion: sha256:b22a9ed29a447b2e503bd9e60fad74dcae2a179b2a04b049227096772d45d173
import json
from pathlib import Path

import duckdb
import pytest

import report_task


NOW = "2026-12-27T00:00:00Z"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db_path = w / "factpull.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, "
            "started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('r1', 'a.vtt', 'h1', 'm', 'p', TIMESTAMPTZ '2026-12-18 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, "
            "current_value VARCHAR, support BIGINT, first_seen TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES "
            "('kd', 'entity', 'decision', 'Use nohup or tmux', NULL, NULL, 'true', 1, "
            "TIMESTAMPTZ '2026-12-18 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.claim_value (claim_key VARCHAR, value VARCHAR, "
            "first_seen TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.claim_value VALUES "
            "('kd', 'use nohup  or tmux', TIMESTAMPTZ '2026-12-18 10:00:00+00'), "
            "('kd', 'use tmux', TIMESTAMPTZ '2026-12-18 11:00:00+00'), "
            "('kd', 'run it in screen', TIMESTAMPTZ '2026-12-18 10:30:00+00')"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, location VARCHAR, "
            "quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "INSERT INTO main.observation VALUES "
            "('o1', 'r1', 'kd', 'a.vtt', NULL, 'chars 0-9', 'use nohup', 0.9)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, claim_key VARCHAR, "
            "status VARCHAR)"
        )
    finally:
        con.close()
    return w, db_path


def _decision_lines(out):
    assert "Decisions (1)\n" in out
    section = out.split("Decisions (1)\n", 1)[1]
    assert "\nOpen action items" in section
    return section.split("\nOpen action items", 1)[0]


def test_ac_report_007_other_wordings(tmp_path, capsys):
    w, db_path = _build_workspace(tmp_path)
    ws = str(w)

    rc = report_task.main(
        ["report", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", ws],
        now=NOW,
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert _decision_lines(captured.out) == (
        '- 2026-12-18 (first read)  Use nohup or tmux\n'
        '    "use nohup" a.vtt [chars 0-9]\n'
        '    also worded as: "run it in screen", "use tmux"\n'
    )

    rc = report_task.main(
        ["report", "--json", "--since", "2026-12-18", "--until", "2026-12-18",
         "--workspace", ws],
        now=NOW,
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    report = json.loads(captured.out)
    decisions = report["decisions"]
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision["also_worded_as"] == ["run it in screen", "use tmux"]
    assert list(decision.keys())[-1] == "also_worded_as"

    con = duckdb.connect(str(db_path))
    try:
        con.execute("DROP TABLE main.claim_value")
    finally:
        con.close()

    rc = report_task.main(
        ["report", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", ws],
        now=NOW,
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    lines = _decision_lines(captured.out)
    assert "also worded as" not in lines
    assert lines == (
        '- 2026-12-18 (first read)  Use nohup or tmux\n'
        '    "use nohup" a.vtt [chars 0-9]\n'
    )