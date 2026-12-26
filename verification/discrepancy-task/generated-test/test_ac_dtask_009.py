# hotdocs-criterion: sha256:458dc14a962e67a4273910e6ba4e5d21d4dcd311fd70162c86a61014110490d6
import os
import time

import duckdb
import pytest

import discrepancy_task


CLAIM_KEY = "attribute|contract|alder|value"


def _build_workspace(base, sent_at_type):
    w = base / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run ("
            "run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('ra', 'a.eml', 1, '2026-12-20 10:00:00+00'::TIMESTAMPTZ), "
            "('rb', 'b.eml', 1, '2026-12-20 10:00:00+00'::TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.observation ("
            "observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
        )
        rows = [
            ("oa", "ra", "a.eml", "m1", "1000", "Alder is 1,000.", "c0"),
            ("ob", "rb", "b.eml", "m2", "10,000", "The Alder contract is 10,000.", "c1"),
            ("oz", "rb", "b.eml", "m9", "5", "5 it is.", "c1"),
        ]
        for oid, rid, sid, mid, value, quote, cid in rows:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [oid, rid, CLAIM_KEY, sid, mid, "attribute", "contract", "Alder", "value",
                 value, quote, cid],
            )
        if sent_at_type == "VARCHAR":
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
            )
            con.execute(
                "INSERT INTO main.message VALUES "
                "('m1', 'ann', '2026-01-05'), ('m2', 'bo', '2026-01-07')"
            )
        else:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.message VALUES "
                "('m1', 'ann', '2026-01-05 09:00:00+00'::TIMESTAMPTZ), "
                "('m2', 'bo', '2026-01-07 09:00:00+00'::TIMESTAMPTZ)"
            )
    finally:
        con.close()
    return str(w)


def _repo_root(base):
    r = base / "repo"
    r.mkdir()
    return str(r)


def test_ambiguous_statements_listed_with_sender_and_date(tmp_path, capsys):
    w = _build_workspace(tmp_path, "VARCHAR")
    repo_root = _repo_root(tmp_path)
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "10000", "--source-wrong", "--note", "x",
         "--workspace", w],
        repo_root=repo_root,
        now="2026-12-26T12:00:00Z",
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert out == (
        'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n'
        + 'oz  b.eml  -  -  "5 it is."  = 5\n'
        + "Name one: factpull correct --id oa ...\n"
    )


def test_timestamptz_sent_at_written_in_utc_whatever_local_tz(tmp_path, capsys):
    w = _build_workspace(tmp_path, "TIMESTAMPTZ")
    repo_root = _repo_root(tmp_path)
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    try:
        rc = discrepancy_task.main(
            ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x",
             "--workspace", w],
            repo_root=repo_root,
            now="2026-12-26T12:00:00Z",
        )
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()
    out = capsys.readouterr().out
    assert rc == 1
    first_line = out.split("\n")[0]
    assert first_line == 'oa  a.eml  ann  2026-01-05T09:00:00Z  "Alder is 1,000."  = 1000'