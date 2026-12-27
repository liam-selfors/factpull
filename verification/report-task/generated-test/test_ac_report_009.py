# hotdocs-criterion: sha256:ef6f25babe86c8635c0f138221fdb1af1b84640554f6dab9bfb0a72b590e521b
import json
import os

import duckdb

import report_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_workspace(tmp_path, variant):
    """variant: 'base', 'nokind' or 'stated'."""
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("facts.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "facts.duckdb")
    con = duckdb.connect(db_path)
    try:
        if variant == "nokind":
            con.execute(
                "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
                "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, "
                "started_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.extraction_run VALUES "
                "('r1', 'a.vtt', 'h1', 'm', 'p1', TIMESTAMPTZ '2026-12-18 10:00:00+00')"
            )
        else:
            con.execute(
                "CREATE TABLE main.extraction_run (run_id VARCHAR, kind VARCHAR, source_id VARCHAR, "
                "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, "
                "started_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.extraction_run VALUES "
                "('r1', 'extraction', 'a.vtt', 'h1', 'm', 'p1', TIMESTAMPTZ '2026-12-18 10:00:00+00')"
            )
            con.execute(
                "INSERT INTO main.extraction_run VALUES "
                "('correction:x9', 'correction', 'a.vtt', 'h1', 'correction', 'correction', "
                "TIMESTAMPTZ '2026-12-27 10:00:00+00')"
            )

        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, sent_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.message VALUES ('a.vtt#2', 'c1', TIMESTAMPTZ '2026-12-16 09:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.conversation VALUES ('c1', TIMESTAMPTZ '2026-12-09 09:00:00+00')"
        )

        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES ('kd', 'entity', 'decision', 'Plastic case', NULL, NULL, "
            "'true', 1, TIMESTAMPTZ '2026-12-18 10:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.claim VALUES ('ka', 'attribute', 'decision', 'Plastic case', 'colour', NULL, "
            "'red', 2, TIMESTAMPTZ '2026-12-18 10:00:00+00')"
        )

        if variant == "stated":
            con.execute(
                "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
                "source_id VARCHAR, message_id VARCHAR, location VARCHAR, value VARCHAR, "
                "target_name VARCHAR, quote VARCHAR, confidence DECIMAL(4,3), "
                "stated_value VARCHAR, correction_id VARCHAR)"
            )
            con.execute(
                "INSERT INTO main.observation VALUES ('o6', 'r1', 'kd', 'a.vtt', 'a.vtt#2', 'chars 0-12', "
                "NULL, NULL, 'plastic case', 0.9, NULL, NULL)"
            )
            con.execute(
                "INSERT INTO main.observation VALUES ('o2', 'r1', 'ka', 'a.vtt', 'a.vtt#2', 'chars 0-6', "
                "'yellow', NULL, 'yellow', 0.9, '$84,000', 'x1')"
            )
            con.execute(
                "INSERT INTO main.observation VALUES ('correction:x9', 'correction:x9', 'ka', 'a.vtt', "
                "'a.vtt#2', 'entered by person:liam', 'red', NULL, 'Paint it red.', 1.0, NULL, NULL)"
            )
        else:
            con.execute(
                "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
                "source_id VARCHAR, message_id VARCHAR, location VARCHAR, value VARCHAR, "
                "target_name VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
            )
            con.execute(
                "INSERT INTO main.observation VALUES ('o6', 'r1', 'kd', 'a.vtt', 'a.vtt#2', 'chars 0-12', "
                "NULL, NULL, 'plastic case', 0.9)"
            )
            con.execute(
                "INSERT INTO main.observation VALUES ('o2', 'r1', 'ka', 'a.vtt', 'a.vtt#2', 'chars 0-6', "
                "'yellow', NULL, 'yellow', 0.9)"
            )
            if variant != "nokind":
                con.execute(
                    "INSERT INTO main.observation VALUES ('correction:x9', 'correction:x9', 'ka', 'a.vtt', "
                    "'a.vtt#2', 'entered by person:liam', 'red', NULL, 'Paint it red.', 1.0)"
                )

        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR)"
        )
    finally:
        con.close()
    assert not os.path.exists(os.path.join(str(w), ".factpull", "ledger"))
    return str(w)


YELLOW = '    2026-12-16 09:00  yellow  a.vtt [message a.vtt#2] "yellow"'
RED_PART = '  red  a.vtt [message a.vtt#2] "Paint it red."'


def test_history_shows_added_fact_while_extraction_run_stays_current(tmp_path, capsys):
    w = build_workspace(tmp_path, "base")
    code = report_task.main(["history", "plastic case", "--workspace", w])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    lines = out.split("\n")
    assert YELLOW in lines, out
    assert any(RED_PART in line for line in lines), out
    assert not any(line.endswith("(earlier version)") for line in lines), out


def test_history_without_kind_column_and_correction_shows_no_red(tmp_path, capsys):
    w = build_workspace(tmp_path, "nokind")
    code = report_task.main(["history", "plastic case", "--workspace", w])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    lines = out.split("\n")
    assert YELLOW in lines, out
    # Timeline lines (indented by four spaces) carry no "red" value; the claim
    # line itself names the claim's current value.
    timeline_lines = [line for line in lines if line.startswith("    ")]
    assert not any("red" in line for line in timeline_lines), out
    assert not any("Paint it red." in line for line in lines), out


def test_history_shows_stated_value_of_corrected_observation(tmp_path, capsys):
    w = build_workspace(tmp_path, "stated")
    code = report_task.main(["history", "plastic case", "--workspace", w])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    lines = out.split("\n")
    expected = '    2026-12-16 09:00  yellow (corrected; stated $84,000)  a.vtt [message a.vtt#2] "yellow"'
    assert expected in lines, out

    code = report_task.main(["history", "plastic case", "--json", "--workspace", w])
    out, err = capsys.readouterr()
    assert code == 0
    assert err == ""
    items = json.loads(out)
    assert len(items) == 1
    claims = field(items[0], "claims")
    timeline = []
    for claim in claims:
        timeline.extend(field(claim, "timeline"))
    assert timeline, out
    o2_entries = [e for e in timeline if field(e, "location") == "chars 0-6"]
    assert len(o2_entries) == 1, out
    assert field(o2_entries[0], "stated") == "$84,000"
    others = [e for e in timeline if field(e, "location") != "chars 0-6"]
    assert others, out
    for e in others:
        assert field(e, "stated") is None