# hotdocs-criterion: sha256:1ddb800742ef6ecab6e4ba09e7d68cef92c1488b47b2b9d28dee1f2f172c25f6
import json
import os

import duckdb

import report_task


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    db_path = w / "facts.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps(str(db_path)) + "\n",
        encoding="utf-8",
    )
    con = duckdb.connect(str(db_path))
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
            "CREATE TABLE main.conversation (conversation_id VARCHAR, "
            "started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.conversation VALUES "
            "('c1', TIMESTAMPTZ '2026-12-16 09:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, "
            "entity_type VARCHAR, entity_name VARCHAR, subject VARCHAR, "
            "target_name VARCHAR, current_value VARCHAR, support BIGINT, "
            "first_seen TIMESTAMPTZ)"
        )
        claims = [
            ("kc", "attribute", "project", "Project Alpha", "cost", None, "2000", 1),
            ("kda", "attribute", "decision", "Ship Friday", "day", None, "friday", 1),
            ("kai", "relationship", "action_item", "Send quote", "owned_by", "Ada", "true", 1),
            ("kad", "attribute", "action_item", "Send quote", "due_date", None, "2026-12-30", 1),
        ]
        for row in claims:
            con.execute(
                "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                "TIMESTAMPTZ '2026-12-18 10:00:00+00')",
                list(row),
            )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, value VARCHAR, target_name VARCHAR, quote VARCHAR, "
            "confidence DECIMAL(4,3))"
        )
        observations = [
            ("o1", "r1", "kc", "a.mbox", "m2", "chars 0-9", "2000", None, "costs 2000", 0.9),
            ("o2", "r1", "kda", "a.mbox", "m1", "chars 0-11", "friday", None, "ship Friday", 0.9),
            ("o3", "r1", "kai", "a.mbox", "m1", "chars 12-20", None, "Ada", "Ada sends", 0.9),
            ("o4", "r1", "kad", "a.mbox", "m2", "chars 21-30", "2026-12-30", None, "by the 30th", 0.9),
        ]
        for row in observations:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                list(row),
            )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, status VARCHAR)"
        )
    finally:
        con.close()
    assert not os.path.exists(os.path.join(str(w), ".factpull", "ledger"))
    return str(w)


def test_ac_report_008_implied_entities_and_closest_names(tmp_path, capsys):
    w = _build_workspace(tmp_path)

    # history --json "project alpha"
    rc = report_task.main(["history", "--json", "--workspace", w, "project alpha"])
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    items = json.loads(captured.out)
    assert isinstance(items, list)
    assert len(items) == 1
    ent = items[0]
    assert ent["claim_key"] == "entity|project|project alpha"
    assert ent["entity_type"] == "project"
    assert ent["name"] == "Project Alpha"
    assert ent["date"] == "2026-12-17"
    assert ent["date_source"] == "said"
    assert ent["replaced_by"] == []
    assert ent["open_discrepancies"] == []
    assert len(ent["claims"]) == 1
    assert ent["claims"][0]["claim_key"] == "kc"
    assert ent["claims"][0]["current_value"] == "2000"

    # report --json
    rc = report_task.main(
        ["report", "--json", "--since", "2026-12-15", "--workspace", w],
        now="2026-12-21T12:00:00Z",
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    report = json.loads(captured.out)
    decisions = report["decisions"]
    assert len(decisions) == 1
    assert decisions[0]["name"] == "Ship Friday"
    assert decisions[0]["date"] == "2026-12-16"
    assert decisions[0]["attributes"] == [{"name": "day", "value": "friday"}]
    action_items = report["action_items"]
    assert len(action_items) == 1
    assert action_items[0]["name"] == "Send quote"
    assert action_items[0]["owner"] == "Ada"
    assert action_items[0]["due"] == "2026-12-30"

    # history with a near-miss name
    rc = report_task.main(["history", "--workspace", w, "Project Alfa"])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == "factpull: no entity named Project Alfa; closest: Project Alpha\n"

    # history with no close name
    rc = report_task.main(["history", "--workspace", w, "zzz"])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.err == "factpull: no entity named zzz\n"