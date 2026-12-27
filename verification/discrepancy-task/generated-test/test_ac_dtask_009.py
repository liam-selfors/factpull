# hotdocs-criterion: sha256:6f8c1063e4d4e3e848f8ce88a627b00a1f1b9a000f30de113fe89a0bf014a9a3
import os
import time

import duckdb

import discrepancy_task


OBS_ROWS = [
    ("oa", "ra", "a.eml", "m1", "1000", "Alder is 1,000.", "c0"),
    ("ob", "rb", "b.eml", "m2", "10,000", "The Alder contract is 10,000.", "c1"),
    ("oz", "rb", "b.eml", "m9", "5", "5 it is.", "c1"),
]


def make_workspace(root, sent_at_tz):
    w = root
    w.mkdir(parents=True, exist_ok=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db = w / "factpull.duckdb"
    con = duckdb.connect(str(db))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "pass_no BIGINT, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('ra', 'a.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
            "('rb', 'b.eml', 1, TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, kind VARCHAR, "
            "entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, "
            "quote VARCHAR, claim_id VARCHAR)"
        )
        for oid, run, src, mid, value, quote, cid in OBS_ROWS:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    oid,
                    run,
                    "attribute|contract|alder|value",
                    src,
                    mid,
                    "attribute",
                    "contract",
                    "Alder",
                    "value",
                    value,
                    quote,
                    cid,
                ],
            )
        if sent_at_tz:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, "
                "sent_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.message VALUES "
                "('m1', 'ann', TIMESTAMPTZ '2026-01-05 09:00:00+00'), "
                "('m2', 'bo', TIMESTAMPTZ '2026-01-07 09:00:00+00')"
            )
        else:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, "
                "sent_at VARCHAR)"
            )
            con.execute(
                "INSERT INTO main.message VALUES "
                "('m1', 'ann', '2026-01-05'), ('m2', 'bo', '2026-01-07')"
            )
    finally:
        con.close()
    return str(w)


def test_ambiguous_statements_listed(tmp_path, capsys):
    w = make_workspace(tmp_path / "w", sent_at_tz=False)
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "10000", "--source-wrong", "--note", "x", "--workspace", w]
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert out == (
        'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n'
        + 'oz  b.eml  -  -  "5 it is."  = 5\n'
        + "Name one: factpull correct --id oa ...\n"
    )


def test_timestamptz_sent_at_written_in_utc(tmp_path, capsys):
    w = make_workspace(tmp_path / "w2", sent_at_tz=True)
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    try:
        discrepancy_task.main(
            ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w]
        )
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()
    out = capsys.readouterr().out
    first = out.split("\n")[0]
    assert first == 'oa  a.eml  ann  2026-01-05T09:00:00Z  "Alder is 1,000."  = 1000'