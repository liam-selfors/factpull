# hotdocs-criterion: sha256:78b2e16f0352063bbc7acf52b78c6d2ec646a8d2ebb052c8e687b14dc6e5e459
import json
import os

import duckdb
import pytest

import report_task


USAGE = "factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_db(path):
    con = duckdb.connect(path)
    try:
        con.execute("SET TimeZone='UTC'")
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
            "model_name VARCHAR, prompt_version VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('r0', 'a.vtt', 'h0', 'm', 'p1', TIMESTAMPTZ '2026-12-10 10:00:00+00'), "
            "('r1', 'a.vtt', 'h1', 'm', 'p1', TIMESTAMPTZ '2026-12-18 10:00:00+00'), "
            "('r2', 'b.docx', 'h2', 'm', 'p1', TIMESTAMPTZ '2026-12-19 09:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, sent_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.message VALUES "
            "('a.vtt#1', 'c1', TIMESTAMPTZ '2026-12-09 10:00:00+00'), "
            "('a.vtt#2', 'c1', TIMESTAMPTZ '2026-12-16 09:00:00+00'), "
            "('b.docx#4', 'c2', NULL)"
        )
        con.execute("CREATE TABLE main.conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ)")
        con.execute(
            "INSERT INTO main.conversation VALUES "
            "('c1', TIMESTAMPTZ '2026-12-09 09:00:00+00'), ('c2', NULL)"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
        )
        fs = "TIMESTAMPTZ '2026-12-10 10:00:00+00'"
        claims = [
            "('kd', 'entity', 'decision', 'Plastic case', NULL, NULL, 'true', 1, " + fs + ")",
            "('ka', 'attribute', 'decision', 'Plastic case', 'colour', NULL, 'yellow', 1, " + fs + ")",
            "('kr', 'relationship', 'decision', 'Plastic case', 'decided_by', 'Jane', 'true', 1, " + fs + ")",
            "('km', 'entity', 'decision', 'Metal case', NULL, NULL, 'true', 1, " + fs + ")",
            "('ks', 'relationship', 'decision', 'Metal case', 'supersedes', 'plastic case', 'true', 1, " + fs + ")",
        ]
        for row in claims:
            con.execute("INSERT INTO main.claim VALUES " + row)
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, value VARCHAR, target_name VARCHAR, "
            "quote VARCHAR, confidence DECIMAL(4,3))"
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
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))",
                list(row),
            )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR)"
        )
        con.execute("INSERT INTO main.discrepancy VALUES ('x1', 'value_conflict', 'ka', 'open')")
    finally:
        con.close()


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    db_path = str(w / "factpull.duckdb")
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps(db_path) + "\n", encoding="utf-8"
    )
    _build_db(db_path)
    assert not os.path.exists(str(w / ".factpull" / "ledger"))
    return str(w)


def test_ac_report_006_history(workspace, capsys):
    w = workspace

    rc = report_task.main(["history", "--json", "--workspace", w, "Plastic case"])
    out, err = capsys.readouterr()
    assert rc == 0, err
    data = json.loads(out)
    assert out == json.dumps(data, ensure_ascii=False, indent=2) + "\n"

    first = data[0]
    assert list(first.keys()) == [
        "claim_key",
        "entity_type",
        "name",
        "date",
        "date_source",
        "replaced_by",
        "open_discrepancies",
        "claims",
    ]
    assert first["claim_key"] == "kd"
    assert first["name"] == "Plastic case"
    assert first["date"] == "2026-12-16"
    assert first["date_source"] == "said"
    assert first["replaced_by"] == ["Metal case"]
    assert first["open_discrepancies"] == ["x1"]

    assert first["claims"][0]["timeline"] == [
        {"value": "blue", "source_id": "a.vtt", "message_id": "a.vtt#1", "location": "chars 0-4",
         "quote": "blue", "said": "2026-12-09T10:00:00Z", "current": False, "stated": None,
         "entered_by": None},
        {"value": "yellow", "source_id": "a.vtt", "message_id": "a.vtt#2", "location": "chars 0-6",
         "quote": "yellow", "said": "2026-12-16T09:00:00Z", "current": True, "stated": None,
         "entered_by": None},
        {"value": "green", "source_id": "b.docx", "message_id": "b.docx#4", "location": "chars 9-14",
         "quote": "green", "said": None, "current": True, "stated": None, "entered_by": None},
    ]

    rc = report_task.main(["history", "Plastic case", "--type", "risk", "--workspace", w])
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == "factpull: no entity named Plastic case\n"

    rc = report_task.main(["history", "Nobody", "--workspace", w])
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == "factpull: no entity named Nobody\n"


@pytest.mark.parametrize(
    "args",
    [["history"], ["history", "a", "b"], ["history", "a", "--type"]],
)
def test_ac_report_006_history_usage(workspace, capsys, args):
    rc = report_task.main(list(args) + ["--workspace", workspace])
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == USAGE