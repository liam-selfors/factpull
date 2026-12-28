# hotdocs-criterion: sha256:7e900d989b4ed78a6c76da5ab6a17bc205d9c1474a9f8aca6876f0ec5d320235
import os
import time

import duckdb
import pytest

import discrepancy_task


OBS_ROWS = [
    ("oa", "ra", "a.eml", "m1", "1000", "Alder is 1,000.", "c0"),
    ("ob", "rb", "b.eml", "m2", "10,000", "The Alder contract is 10,000.", "c1"),
    ("oz", "rb", "b.eml", "m9", "5", "5 it is.", "c1"),
]


def build_workspace(tmp_path, sent_at_tz):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "pass_no BIGINT, started_at TIMESTAMPTZ)"
        )
        for run_id, source_id in (("ra", "a.eml"), ("rb", "b.eml")):
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                [run_id, source_id, 1, "2026-12-20 10:00:00+00"],
            )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, kind VARCHAR, "
            "entity_type VARCHAR, entity_name VARCHAR, attribute VARCHAR, value VARCHAR, "
            "quote VARCHAR, claim_id VARCHAR)"
        )
        for oid, run_id, source_id, message_id, value, quote, claim_id in OBS_ROWS:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    oid,
                    run_id,
                    "attribute|contract|alder|value",
                    source_id,
                    message_id,
                    "attribute",
                    "contract",
                    "Alder",
                    "value",
                    value,
                    quote,
                    claim_id,
                ],
            )
        if sent_at_tz:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at TIMESTAMPTZ)"
            )
            for mid, sender, at in (
                ("m1", "ann", "2026-01-05 09:00:00+00"),
                ("m2", "bo", "2026-01-07 09:00:00+00"),
            ):
                con.execute(
                    "INSERT INTO main.message VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
                    [mid, sender, at],
                )
        else:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
            )
            for mid, sender, at in (("m1", "ann", "2026-01-05"), ("m2", "bo", "2026-01-07")):
                con.execute("INSERT INTO main.message VALUES (?, ?, ?)", [mid, sender, at])
    finally:
        con.close()
    return str(w)


def test_ambiguous_statements_listed_and_nothing_recorded(tmp_path, capsys):
    w = build_workspace(tmp_path, sent_at_tz=False)
    code = discrepancy_task.main(
        ["correct", "Alder", "value", "10000", "--source-wrong", "--note", "x", "--workspace", w]
    )
    out = capsys.readouterr().out
    assert code == 1
    assert out == (
        'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n'
        + 'oz  b.eml  -  -  "5 it is."  = 5\n'
        + "Name one: factpull correct --id oa ...\n"
    )
    ledger = os.path.join(w, ".factpull", "ledger")
    assert not os.path.exists(os.path.join(ledger, "corrections.jsonl"))


def test_timestamptz_sent_at_written_in_utc(tmp_path, capsys):
    w = build_workspace(tmp_path, sent_at_tz=True)
    saved = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    try:
        discrepancy_task.main(
            ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w]
        )
    finally:
        if saved is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = saved
        time.tzset()
    out = capsys.readouterr().out
    assert out.split("\n")[0] == (
        'oa  a.eml  ann  2026-01-05T09:00:00Z  "Alder is 1,000."  = 1000'
    )