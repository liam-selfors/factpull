# hotdocs-criterion: sha256:324faed3dcf4b50ec9ff97e92e1f7d6160ba6db0036e36ca7f4255394c3f9710
import os
from pathlib import Path

import duckdb

import report_task


def _repo_root():
    gen = next(p for p in Path(report_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _build_database(db_path):
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run ("
            "run_id VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
            "model_name VARCHAR, prompt_version VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.message ("
            "message_id VARCHAR, conversation_id VARCHAR, sent_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.conversation ("
            "conversation_id VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.claim ("
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.observation ("
            "observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, value VARCHAR, target_name VARCHAR, "
            "quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "CREATE TABLE main.discrepancy ("
            "discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR)"
        )

        runs = [
            ("r0", "a.vtt", "h0", "m", "p1", "2026-12-10 10:00:00+00"),
            ("r1", "a.vtt", "h1", "m", "p1", "2026-12-18 10:00:00+00"),
            ("r2", "b.docx", "h2", "m", "p1", "2026-12-19 09:00:00+00"),
        ]
        for row in runs:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )

        messages = [
            ("a.vtt#1", "c1", "2026-12-09 10:00:00+00"),
            ("a.vtt#2", "c1", "2026-12-16 09:00:00+00"),
            ("b.docx#4", "c2", None),
        ]
        for row in messages:
            con.execute(
                "INSERT INTO main.message VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )

        conversations = [
            ("c1", "2026-12-09 09:00:00+00"),
            ("c2", None),
        ]
        for row in conversations:
            con.execute(
                "INSERT INTO main.conversation VALUES (?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )

        first_seen = "2026-12-10 10:00:00+00"
        claims = [
            ("kd", "entity", "decision", "Plastic case", None, None, "true", 1),
            ("ka", "attribute", "decision", "Plastic case", "colour", None, "yellow", 1),
            ("kr", "relationship", "decision", "Plastic case", "decided_by", "Jane", "true", 1),
            ("km", "entity", "decision", "Metal case", None, None, "true", 1),
            ("ks", "relationship", "decision", "Metal case", "supersedes", "plastic case", "true", 1),
        ]
        for row in claims:
            con.execute(
                "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row) + [first_seen],
            )

        observations = [
            ("o1", "r0", "ka", "a.vtt", "a.vtt#1", "chars 0-4", "blue", None, "blue", "0.9"),
            ("o2", "r1", "ka", "a.vtt", "a.vtt#2", "chars 0-6", "yellow", None, "yellow", "0.9"),
            ("o3", "r1", "ka", "a.vtt", "a.vtt#2", "chars 0-6", "yellow", None, "yellow", "0.8"),
            ("o4", "r2", "ka", "b.docx", "b.docx#4", "chars 9-14", "green", None, "green", "0.7"),
            ("o5", "r1", "kr", "a.vtt", "a.vtt#2", "chars 10-14", None, "Jane", "Jane", "0.9"),
            ("o6", "r1", "kd", "a.vtt", "a.vtt#2", "chars 0-12", None, None, "plastic case", "0.9"),
            ("o7", "r1", "km", "a.vtt", "a.vtt#2", "chars 20-30", None, None, "metal case", "0.9"),
            ("o8", "r1", "ks", "a.vtt", "a.vtt#2", "chars 20-30", None, "plastic case", "metal case", "0.9"),
        ]
        for row in observations:
            con.execute(
                "INSERT INTO main.observation VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))",
                list(row),
            )

        con.execute(
            "INSERT INTO main.discrepancy VALUES (?, ?, ?, ?)",
            ["x1", "value_conflict", "ka", "open"],
        )
    finally:
        con.close()


def test_history_text_shows_dates_replacement_discrepancies_and_timelines(tmp_path, capsys):
    w = tmp_path / "w"
    w.mkdir()
    db_name = "facts.duckdb"
    toml_text = "[output]\n" + "duckdb_path = " + repr(db_name) + "\n"
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")
    _build_database(str(w / db_name))

    assert not os.path.exists(os.path.join(str(w), ".factpull", "ledger"))

    rc = report_task.main(
        ["history", "plastic  CASE", "--workspace", str(w)],
        repo_root=_repo_root(),
        now="2026-12-21T00:00:00Z",
    )
    captured = capsys.readouterr()

    expected = (
        'decision "Plastic case"  2026-12-16  replaced by Metal case\n'
        '  open discrepancies: x1\n'
        '  colour: yellow\n'
        '    2026-12-09 10:00  blue  a.vtt [message a.vtt#1] "blue"  (earlier version)\n'
        '    2026-12-16 09:00  yellow  a.vtt [message a.vtt#2] "yellow"\n'
        '    undated  green  b.docx [message b.docx#4] "green"\n'
        '  decided_by -> "Jane"\n'
        '    2026-12-16 09:00  Jane  a.vtt [message a.vtt#2] "Jane"\n'
    )

    assert rc == 0
    assert captured.err == ""
    assert captured.out == expected