# hotdocs-criterion: sha256:1a907a8aece11fb8a012db2b6147809188017cf3a89b1ae9b18be01e91d12fbb
import json
import os

import duckdb

import report_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EXPECTED_DECISION_LINES = (
    '- 2026-12-18 (first read)  Use nohup or tmux\n'
    '    "use nohup" a.vtt [chars 0-9]\n'
    '    also worded as: "run it in screen", "use tmux"\n'
)

EXPECTED_DECISION_LINES_NO_WORDINGS = (
    '- 2026-12-18 (first read)  Use nohup or tmux\n'
    '    "use nohup" a.vtt [chars 0-9]\n'
)


def _build_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("fp.duckdb") + "\n",
        encoding="utf-8",
    )
    (ws / ".factpull" / "ledger").mkdir(parents=True)
    db_path = str(ws / "fp.duckdb")
    con = duckdb.connect(db_path)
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
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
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
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    return str(ws), db_path, str(repo_root)


def _decision_lines(stdout):
    head = "Decisions (1)\n"
    assert head in stdout, stdout
    rest = stdout.split(head, 1)[1]
    marker = "\nOpen action items ("
    assert marker in rest, stdout
    return rest.split(marker, 1)[0]


NOW = "2026-12-27T12:00:00Z"


def test_ac_report_007_other_wordings(tmp_path, capsys):
    ws, db_path, repo_root = _build_workspace(tmp_path)

    rc = report_task.main(
        ["report", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", ws],
        repo_root=repo_root,
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert _decision_lines(out.out) == EXPECTED_DECISION_LINES

    rc = report_task.main(
        ["report", "--json", "--since", "2026-12-18", "--until", "2026-12-18",
         "--workspace", ws],
        repo_root=repo_root,
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    report = json.loads(out.out)
    decisions = report["decisions"]
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision["also_worded_as"] == ["run it in screen", "use tmux"]
    assert list(decision.keys())[-1] == "also_worded_as"

    con = duckdb.connect(db_path)
    try:
        con.execute("DROP TABLE main.claim_value")
    finally:
        con.close()

    rc = report_task.main(
        ["report", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", ws],
        repo_root=repo_root,
        now=NOW,
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = _decision_lines(out.out)
    assert "also worded as" not in lines
    assert lines == EXPECTED_DECISION_LINES_NO_WORDINGS