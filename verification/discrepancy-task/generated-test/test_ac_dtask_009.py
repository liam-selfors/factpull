# hotdocs-criterion: sha256:bcddfc3b4ce7a3e3793e35f111ab00ee43539ef6d240d6d44cd5b81a580c46e2
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


NOW = "2026-12-28T00:00:00Z"


def _repo_root():
    for p in Path(discrepancy_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _make_workspace(base, sent_at_timestamptz):
    w = Path(base)
    w.mkdir(parents=True, exist_ok=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)

    started = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    con = duckdb.connect(str(w / "factpull.duckdb"))
    try:
        con.execute(
            "CREATE TABLE main.extraction_run ("
            "run_id VARCHAR, source_id VARCHAR, pass_no BIGINT, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?)",
            ["ra", "a.eml", 1, started],
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?)",
            ["rb", "b.eml", 1, started],
        )

        con.execute(
            "CREATE TABLE main.observation ("
            "observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "attribute VARCHAR, value VARCHAR, quote VARCHAR, claim_id VARCHAR)"
        )
        ck = "attribute|contract|alder|value"
        rows = [
            ("oa", "ra", "a.eml", "m1", "1000", "Alder is 1,000.", "c0"),
            ("ob", "rb", "b.eml", "m2", "10,000", "The Alder contract is 10,000.", "c1"),
            ("oz", "rb", "b.eml", "m9", "5", "5 it is.", "c1"),
        ]
        for oid, rid, sid, mid, value, quote, cid in rows:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [oid, rid, ck, sid, mid, "attribute", "contract", "Alder", "value", value, quote, cid],
            )

        if sent_at_timestamptz:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.message VALUES (?, ?, ?)",
                ["m1", "ann", datetime(2026, 1, 5, 9, 0, 0, tzinfo=timezone.utc)],
            )
            con.execute(
                "INSERT INTO main.message VALUES (?, ?, ?)",
                ["m2", "bo", datetime(2026, 1, 7, 9, 0, 0, tzinfo=timezone.utc)],
            )
        else:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
            )
            con.execute("INSERT INTO main.message VALUES (?, ?, ?)", ["m1", "ann", "2026-01-05"])
            con.execute("INSERT INTO main.message VALUES (?, ?, ?)", ["m2", "bo", "2026-01-07"])
    finally:
        con.close()
    return str(w)


def _no_ask(question):
    raise AssertionError("ask must not be called when a verb is given")


def test_ac_dtask_009_several_statements_listed(tmp_path, capsys):
    w = _make_workspace(tmp_path / "ws", sent_at_timestamptz=False)
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "10000", "--source-wrong", "--note", "x", "--workspace", w],
        repo_root=_repo_root(),
        now=NOW,
        ask=_no_ask,
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert out == (
        'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n'
        + 'oz  b.eml  -  -  "5 it is."  = 5\n'
        + "Name one: factpull correct --id oa ...\n"
    )


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="time.tzset is unavailable")
def test_ac_dtask_009_timestamptz_sent_at_written_in_utc(tmp_path, capsys):
    w = _make_workspace(tmp_path / "ws_tz", sent_at_timestamptz=True)
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    try:
        capsys.readouterr()
        discrepancy_task.main(
            ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w],
            repo_root=_repo_root(),
            now=NOW,
            ask=_no_ask,
        )
        out = capsys.readouterr().out
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()
    first_line = out.split("\n")[0]
    assert first_line == 'oa  a.eml  ann  2026-01-05T09:00:00Z  "Alder is 1,000."  = 1000'