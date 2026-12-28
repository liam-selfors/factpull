# hotdocs-criterion: sha256:306027698c9afb1efaf6a1496b9047ed4f9f62329596d4fc6914875c726a55fa
import json
from pathlib import Path

import duckdb
import pytest

import report_task


YELLOW_LINE = '    2026-12-16 09:00  yellow  a.vtt [message a.vtt#2] "yellow"'
RED_PART = '  red  a.vtt [message a.vtt#2] "Paint it red."'
CORRECTED_YELLOW_LINE = (
    '    2026-12-16 09:00  yellow (corrected; stated $84,000)  a.vtt [message a.vtt#2] "yellow"'
)
ENTERED_RED_PART = '  red (entered by person:liam)  a.vtt [message a.vtt#2] "Paint it red."'


def _repo_root():
    gen = next(p for p in Path(report_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _build(w, kind_col=True, correction=True, obs_extra=None):
    """Create workspace w with factpull.toml and a DuckDB file holding the fixture tables.

    obs_extra: list of (column_name, {observation_id: value}) extra VARCHAR columns on observation.
    """
    w = Path(w)
    w.mkdir(parents=True, exist_ok=True)
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    obs_extra = obs_extra or []
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        if kind_col:
            con.execute(
                "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
                "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, started_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                ["r1", "extraction", "a.vtt", "h1", "m", "p1", "2026-12-18 10:00:00+00"],
            )
            if correction:
                con.execute(
                    "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                    ["correction:x9", "correction", "a.vtt", "h1", "correction", "correction",
                     "2026-12-27 10:00:00+00"],
                )
        else:
            con.execute(
                "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
                "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, started_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                ["r1", "a.vtt", "h1", "m", "p1", "2026-12-18 10:00:00+00"],
            )
            if correction:
                con.execute(
                    "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                    ["correction:x9", "a.vtt", "h1", "correction", "correction",
                     "2026-12-27 10:00:00+00"],
                )

        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, sent_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.message VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
            ["a.vtt#2", "c1", "2026-12-16 09:00:00+00"],
        )
        con.execute("CREATE TABLE main.conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ)")
        con.execute(
            "INSERT INTO main.conversation VALUES (?, CAST(? AS TIMESTAMPTZ))",
            ["c1", "2026-12-09 09:00:00+00"],
        )

        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            ["kd", "entity", "decision", "Plastic case", None, None, "true", 1, "2026-12-18 10:00:00+00"],
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            ["ka", "attribute", "decision", "Plastic case", "colour", None, "red", 2, "2026-12-18 10:00:00+00"],
        )

        extra_cols_sql = "".join(", " + name + " VARCHAR" for name, _ in obs_extra)
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, value VARCHAR, target_name VARCHAR, "
            "quote VARCHAR, confidence DECIMAL(4,3)" + extra_cols_sql + ")"
        )
        rows = [
            ["o6", "r1", "kd", "a.vtt", "a.vtt#2", "chars 0-12", None, None, "plastic case", 0.9],
            ["o2", "r1", "ka", "a.vtt", "a.vtt#2", "chars 0-6", "yellow", None, "yellow", 0.9],
        ]
        if correction:
            rows.append(
                ["correction:x9", "correction:x9", "ka", "a.vtt", "a.vtt#2", "entered by person:liam",
                 "red", None, "Paint it red.", 1.0]
            )
        placeholders = ", ".join(["?"] * 9 + ["CAST(? AS DECIMAL(4,3))"] + ["?"] * len(obs_extra))
        for row in rows:
            extra_vals = [values.get(row[0]) for _, values in obs_extra]
            con.execute("INSERT INTO main.observation VALUES (" + placeholders + ")", row + extra_vals)

        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR)"
        )
    finally:
        con.close()
    assert not (w / ".factpull" / "ledger").exists()
    return str(w)


def _run(w, capsys, json_mode=False):
    argv = ["history", "plastic case"]
    if json_mode:
        argv.append("--json")
    argv += ["--workspace", w]
    capsys.readouterr()
    rc = report_task.main(argv, repo_root=_repo_root(), now="2026-12-27T12:00:00Z")
    out, err = capsys.readouterr()
    return rc, out, err


def test_history_with_correction_run_and_added_fact(tmp_path, capsys):
    w = _build(tmp_path / "w1")
    rc, out, err = _run(w, capsys)
    assert rc == 0
    assert err == ""
    lines = out.split("\n")
    assert YELLOW_LINE in lines
    assert any(RED_PART in line for line in lines)
    assert not any(line.endswith("(earlier version)") for line in lines)


def test_history_without_kind_column_and_without_correction(tmp_path, capsys):
    w = _build(tmp_path / "w2", kind_col=False, correction=False)
    rc, out, err = _run(w, capsys)
    assert rc == 0
    assert err == ""
    lines = out.split("\n")
    assert YELLOW_LINE in lines
    assert not any('"Paint it red."' in line for line in lines)


def test_history_stated_value_from_correction(tmp_path, capsys):
    w = _build(
        tmp_path / "w3",
        obs_extra=[
            ("stated_value", {"o2": "$84,000"}),
            ("correction_id", {"o2": "x1"}),
        ],
    )
    rc, out, err = _run(w, capsys)
    assert rc == 0
    assert err == ""
    lines = out.split("\n")
    assert CORRECTED_YELLOW_LINE in lines

    rc, out, err = _run(w, capsys, json_mode=True)
    assert rc == 0
    assert err == ""
    items = json.loads(out)
    entries = []
    for item in items:
        for claim in item["claims"]:
            entries.extend(claim["timeline"])
    assert entries
    yellow = [e for e in entries if e["value"] == "yellow"]
    assert len(yellow) == 1
    assert yellow[0]["stated"] == "$84,000"
    others = [e for e in entries if e["value"] != "yellow"]
    assert others
    for e in others:
        assert e["stated"] is None


def test_history_entered_by_column(tmp_path, capsys):
    w = _build(
        tmp_path / "w4",
        obs_extra=[("entered_by", {"correction:x9": "person:liam"})],
    )
    rc, out, err = _run(w, capsys)
    assert rc == 0
    assert err == ""
    lines = out.split("\n")
    assert any(ENTERED_RED_PART in line for line in lines)
    assert YELLOW_LINE in lines