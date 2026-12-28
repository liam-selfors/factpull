# hotdocs-criterion: sha256:da6e729d85d84a08b679c5843f554a066f8fe51933ba31ac5e25e9e747551977
import os
import time
from pathlib import Path

import duckdb
import pytest

import discrepancy_task


def _repo_root():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


OBS_ROWS = [
    ("oa", "ra", "a.eml", "m1", "1000", "Alder is 1,000.", "c0"),
    ("ob", "rb", "b.eml", "m2", "10,000", "The Alder contract is 10,000.", "c1"),
    ("oz", "rb", "b.eml", "m9", "5", "5 it is.", "c1"),
]


def _make_workspace(root, sent_at_tz):
    w = root
    w.mkdir(parents=True, exist_ok=True)
    (w / "factpull.toml").write_text("", encoding="utf-8")
    (w / ".factpull" / "ledger").mkdir(parents=True)
    con = duckdb.connect(str(w / "factpull.duckdb"))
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
                    oid, run, "attribute|contract|alder|value", src, mid, "attribute",
                    "contract", "Alder", "value", value, quote, cid,
                ],
            )
        if sent_at_tz:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at TIMESTAMPTZ)"
            )
            con.execute(
                "INSERT INTO main.message VALUES "
                "('m1', 'ann', TIMESTAMPTZ '2026-01-05 09:00:00+00'), "
                "('m2', 'bo', TIMESTAMPTZ '2026-01-07 09:00:00+00')"
            )
        else:
            con.execute(
                "CREATE TABLE main.message (message_id VARCHAR, sender VARCHAR, sent_at VARCHAR)"
            )
            con.execute(
                "INSERT INTO main.message VALUES ('m1', 'ann', '2026-01-05'), ('m2', 'bo', '2026-01-07')"
            )
    finally:
        con.close()
    return str(w)


def test_ambiguous_statements_listed_and_nothing_recorded(tmp_path, capsys):
    w = _make_workspace(tmp_path / "ws", sent_at_tz=False)
    capsys.readouterr()
    rc = discrepancy_task.main(
        ["correct", "Alder", "value", "10000", "--source-wrong", "--note", "x", "--workspace", w],
        repo_root=_repo_root(),
        now="2026-12-27T12:00:00Z",
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert out == (
        'oa  a.eml  ann  2026-01-05  "Alder is 1,000."  = 1000\n'
        + 'oz  b.eml  -  -  "5 it is."  = 5\n'
        + "Name one: factpull correct --id oa ...\n"
    )
    ledger = Path(w) / ".factpull" / "ledger"
    assert not (ledger / "corrections.jsonl").exists() or (
        (ledger / "corrections.jsonl").read_text(encoding="utf-8").strip() == ""
    )


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="time.tzset unavailable")
def test_timestamptz_sent_at_written_in_utc(tmp_path, capsys):
    w = _make_workspace(tmp_path / "ws", sent_at_tz=True)
    old_tz = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    try:
        capsys.readouterr()
        rc = discrepancy_task.main(
            ["correct", "Alder", "value", "1200", "--source-wrong", "--note", "x", "--workspace", w],
            repo_root=_repo_root(),
            now="2026-12-27T12:00:00Z",
        )
        out = capsys.readouterr().out
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()
    assert rc == 1
    first_line = out.split("\n")[0]
    assert first_line == 'oa  a.eml  ann  2026-01-05T09:00:00Z  "Alder is 1,000."  = 1000'