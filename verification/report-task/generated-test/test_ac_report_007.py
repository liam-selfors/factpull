# hotdocs-criterion: sha256:41dbb7ae12d2783601f000ecc5c83594c54b4f1a83d1ee49b1745be088a6452f
import json
from pathlib import Path

import duckdb

import report_task


NOW = "2026-12-24T00:00:00Z"


def _repo_root():
    for p in Path(report_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _make_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("fact.duckdb") + "\n",
        encoding="utf-8",
    )
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db_path = str(w / "fact.duckdb")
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
    return str(w), db_path


def _decision_lines(out):
    lines = out.splitlines(keepends=True)
    start = None
    for i, line in enumerate(lines):
        if line.startswith("Decisions ("):
            start = i + 1
            break
    assert start is not None, out
    result = []
    for line in lines[start:]:
        if line == "\n":
            break
        result.append(line)
    return "".join(result)


def test_ac_report_007(tmp_path, capsys):
    w, db_path = _make_workspace(tmp_path)
    repo_root = _repo_root()

    rc = report_task.main(
        ["report", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", w],
        repo_root=repo_root,
        now=NOW,
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert _decision_lines(captured.out) == (
        "- 2026-12-18 (first read)  Use nohup or tmux\n"
        '    "use nohup" a.vtt [chars 0-9]\n'
        '    also worded as: "run it in screen", "use tmux"\n'
    )

    rc = report_task.main(
        ["report", "--json", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", w],
        repo_root=repo_root,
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

    con = duckdb.connect(db_path)
    try:
        con.execute("DROP TABLE main.claim_value")
    finally:
        con.close()

    rc = report_task.main(
        ["report", "--since", "2026-12-18", "--until", "2026-12-18", "--workspace", w],
        repo_root=repo_root,
        now=NOW,
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    lines = _decision_lines(captured.out)
    assert "also worded as" not in lines
    assert lines == (
        "- 2026-12-18 (first read)  Use nohup or tmux\n"
        '    "use nohup" a.vtt [chars 0-9]\n'
    )