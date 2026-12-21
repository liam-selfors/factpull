# hotdocs-criterion: sha256:8d855d8fd9404cfb4f296a1c95de1e7aa1ca1f64648d64bedaa57366598a8f26
import json
from pathlib import Path

import duckdb
import pytest

import report_task


USAGE = "factpull: usage: factpull history NAME [--type TYPE] [--json] [--workspace DIR]\n"


def _tool_root():
    for p in Path(report_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("test.duckdb") + "\n",
        encoding="utf-8",
    )
    db = w / "test.duckdb"
    con = duckdb.connect(str(db))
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
    for row in [
        "('kd', 'entity', 'decision', 'Plastic case', NULL, NULL, 'true', 1, " + fs + ")",
        "('ka', 'attribute', 'decision', 'Plastic case', 'colour', NULL, 'yellow', 1, " + fs + ")",
        "('kr', 'relationship', 'decision', 'Plastic case', 'decided_by', 'Jane', 'true', 1, " + fs + ")",
        "('km', 'entity', 'decision', 'Metal case', NULL, NULL, 'true', 1, " + fs + ")",
        "('ks', 'relationship', 'decision', 'Metal case', 'supersedes', 'plastic case', 'true', 1, " + fs + ")",
    ]:
        con.execute("INSERT INTO main.claim VALUES " + row)
    con.execute(
        "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
        "source_id VARCHAR, message_id VARCHAR, location VARCHAR, value VARCHAR, target_name VARCHAR, "
        "quote VARCHAR, confidence DECIMAL(4,3))"
    )
    for row in [
        "('o1', 'r0', 'ka', 'a.vtt', 'a.vtt#1', 'chars 0-4', 'blue', NULL, 'blue', 0.9)",
        "('o2', 'r1', 'ka', 'a.vtt', 'a.vtt#2', 'chars 0-6', 'yellow', NULL, 'yellow', 0.9)",
        "('o3', 'r1', 'ka', 'a.vtt', 'a.vtt#2', 'chars 0-6', 'yellow', NULL, 'yellow', 0.8)",
        "('o4', 'r2', 'ka', 'b.docx', 'b.docx#4', 'chars 9-14', 'green', NULL, 'green', 0.7)",
        "('o5', 'r1', 'kr', 'a.vtt', 'a.vtt#2', 'chars 10-14', NULL, 'Jane', 'Jane', 0.9)",
        "('o6', 'r1', 'kd', 'a.vtt', 'a.vtt#2', 'chars 0-12', NULL, NULL, 'plastic case', 0.9)",
        "('o7', 'r1', 'km', 'a.vtt', 'a.vtt#2', 'chars 20-30', NULL, NULL, 'metal case', 0.9)",
        "('o8', 'r1', 'ks', 'a.vtt', 'a.vtt#2', 'chars 20-30', NULL, 'plastic case', 'metal case', 0.9)",
    ]:
        con.execute("INSERT INTO main.observation VALUES " + row)
    con.execute(
        "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR)"
    )
    con.execute("INSERT INTO main.discrepancy VALUES ('x1', 'value_conflict', 'ka', 'open')")
    con.close()
    assert not (w / ".factpull" / "ledger").exists()
    return str(w)


@pytest.fixture
def workspace(tmp_path):
    return _build_workspace(tmp_path)


def test_history_json_timeline_and_entity_fields(workspace, capsys):
    w = workspace
    rc = report_task.main(
        ["history", "--json", "--workspace", w, "Plastic case"], repo_root=_tool_root()
    )
    out, err = capsys.readouterr()
    assert rc == 0, err
    data = json.loads(out)
    assert data[0]["claims"][0]["timeline"] == [
        {"value": "blue", "source_id": "a.vtt", "message_id": "a.vtt#1", "location": "chars 0-4",
         "quote": "blue", "said": "2026-12-09T10:00:00Z", "current": False},
        {"value": "yellow", "source_id": "a.vtt", "message_id": "a.vtt#2", "location": "chars 0-6",
         "quote": "yellow", "said": "2026-12-16T09:00:00Z", "current": True},
        {"value": "green", "source_id": "b.docx", "message_id": "b.docx#4", "location": "chars 9-14",
         "quote": "green", "said": None, "current": True},
    ]
    entity = data[0]
    assert list(entity.keys()) == [
        "claim_key", "entity_type", "name", "date", "date_source",
        "replaced_by", "open_discrepancies", "claims",
    ]
    assert entity["claim_key"] == "kd"
    assert entity["name"] == "Plastic case"
    assert entity["date"] == "2026-12-16"
    assert entity["date_source"] == "said"
    assert entity["replaced_by"] == ["Metal case"]
    assert entity["open_discrepancies"] == ["x1"]
    assert out == json.dumps(data, ensure_ascii=False, indent=2) + "\n"


@pytest.mark.parametrize(
    "args, name",
    [
        (["history", "Plastic case", "--type", "risk"], "Plastic case"),
        (["history", "Nobody"], "Nobody"),
    ],
)
def test_history_no_entity(workspace, capsys, args, name):
    rc = report_task.main(args + ["--workspace", workspace], repo_root=_tool_root())
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == "factpull: no entity named " + name + "\n"


@pytest.mark.parametrize(
    "args",
    [
        ["history"],
        ["history", "a", "b"],
        ["history", "a", "--type"],
    ],
)
def test_history_usage_errors(workspace, capsys, args):
    rc = report_task.main(args + ["--workspace", workspace], repo_root=_tool_root())
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == USAGE