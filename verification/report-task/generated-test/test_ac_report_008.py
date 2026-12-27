# hotdocs-criterion: sha256:f6837a5db9ddb8421c595c4d829d6866e229c2f500f04a4e3489f8f1ba3b0176
import json
import os

import duckdb
import pytest

import report_task


def build_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "factpull.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, "
            "started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('r1', 'a.mbox', 'h1', 'm', 'p', TIMESTAMPTZ '2026-12-18 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, "
            "sent_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.message VALUES "
            "('m1', 'c1', TIMESTAMPTZ '2026-12-16 09:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.message VALUES "
            "('m2', 'c1', TIMESTAMPTZ '2026-12-17 09:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.conversation VALUES "
            "('c1', TIMESTAMPTZ '2026-12-16 09:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
        )
        claims = [
            ("kc", "attribute", "project", "Project Alpha", "cost", None, "2000", 1),
            ("kda", "attribute", "decision", "Ship Friday", "day", None, "friday", 1),
            ("kai", "relationship", "action_item", "Send quote", "owned_by", "Ada", "true", 1),
            ("kad", "attribute", "action_item", "Send quote", "due_date", None, "2026-12-30", 1),
        ]
        for c in claims:
            con.execute(
                "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                "TIMESTAMPTZ '2026-12-18 10:00:00+00')",
                list(c),
            )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, location VARCHAR, "
            "value VARCHAR, target_name VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        observations = [
            ("o1", "r1", "kc", "a.mbox", "m2", "chars 0-9", "2000", None, "costs 2000", 0.9),
            ("o2", "r1", "kda", "a.mbox", "m1", "chars 0-11", "friday", None, "ship Friday", 0.9),
            ("o3", "r1", "kai", "a.mbox", "m1", "chars 12-20", None, "Ada", "Ada sends", 0.9),
            ("o4", "r1", "kad", "a.mbox", "m2", "chars 21-30", "2026-12-30", None, "by the 30th", 0.9),
        ]
        for o in observations:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                list(o),
            )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, status VARCHAR)"
        )
    finally:
        con.close()
    assert not os.path.exists(str(w / ".factpull" / "ledger"))
    return str(w)


@pytest.fixture
def workspace(tmp_path):
    return build_workspace(tmp_path)


def test_history_json_includes_implied_entity(workspace, capsys):
    code = report_task.main(["history", "--json", "--workspace", workspace, "project alpha"])
    out = capsys.readouterr()
    assert code == 0, out.err
    items = json.loads(out.out)
    assert len(items) == 1
    e = items[0]
    assert e["claim_key"] == "entity|project|project alpha"
    assert e["entity_type"] == "project"
    assert e["name"] == "Project Alpha"
    assert e["date"] == "2026-12-17"
    assert e["date_source"] == "said"
    assert e["replaced_by"] == []
    assert e["open_discrepancies"] == []
    assert len(e["claims"]) == 1
    assert e["claims"][0]["claim_key"] == "kc"
    assert e["claims"][0]["current_value"] == "2000"


def test_report_json_includes_implied_decision_and_item(workspace, capsys):
    code = report_task.main(
        ["report", "--json", "--since", "2026-12-15", "--workspace", workspace],
        now="2026-12-21T12:00:00Z",
    )
    out = capsys.readouterr()
    assert code == 0, out.err
    report = json.loads(out.out)
    decisions = report["decisions"]
    assert len(decisions) == 1
    d = decisions[0]
    assert d["name"] == "Ship Friday"
    assert d["date"] == "2026-12-16"
    assert d["attributes"] == [{"name": "day", "value": "friday"}]
    items = report["action_items"]
    assert len(items) == 1
    i = items[0]
    assert i["name"] == "Send quote"
    assert i["owner"] == "Ada"
    assert i["due"] == "2026-12-30"


def test_history_no_entity_names_closest(workspace, capsys):
    code = report_task.main(["history", "--workspace", workspace, "Project Alfa"])
    out = capsys.readouterr()
    assert code == 1
    assert out.err == "factpull: no entity named Project Alfa; closest: Project Alpha\n"


def test_history_no_entity_no_close_names(workspace, capsys):
    code = report_task.main(["history", "--workspace", workspace, "zzz"])
    out = capsys.readouterr()
    assert code == 1
    assert out.err == "factpull: no entity named zzz\n"