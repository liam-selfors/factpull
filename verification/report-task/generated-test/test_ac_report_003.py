# hotdocs-criterion: sha256:f686bc458b9eb8ef7237bcec1f3f4fc359f7ab744ba0e033a153c2aab18b8c18
import json
import os

import duckdb

import report_task


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("facts.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "facts.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, "
            "started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES "
            "('r1', 'a.vtt', 'h1', 'm', 'p', TIMESTAMPTZ '2026-12-18 10:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, "
            "sent_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.message VALUES "
            "('m2', 'c1', TIMESTAMPTZ '2026-12-16 09:05:00+00'), "
            "('m3', 'c1', TIMESTAMPTZ '2026-12-16 09:10:00+00'), "
            "('m5', 'c1', NULL), "
            "('m6', 'c1', TIMESTAMPTZ '2026-12-17 09:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.conversation VALUES "
            "('c1', TIMESTAMPTZ '2026-12-01 08:00:00+00')"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, "
            "current_value VARCHAR, support BIGINT, first_seen TIMESTAMPTZ)"
        )
        claims = [
            ("ki1", "entity", "action_item", "Send the quote", None, None, "true", 1),
            ("kio", "relationship", "action_item", "Send the quote", "owned_by", "Sam", "true", 1),
            ("kdue", "attribute", "action_item", "Send the quote", "due_date", None, "2026-12-18", 1),
            ("ki2", "entity", "action_item", "Order samples", None, None, "true", 1),
            ("kst", "attribute", "action_item", "Order samples", "status", None, "Done", 1),
            ("ki3", "entity", "action_item", "Book the room", None, None, "true", 1),
            ("ki4", "entity", "action_item", "Print labels", None, None, "true", 1),
            ("kow", "attribute", "action_item", "Print labels", "owner", None, "Ana", 1),
            ("kd4", "attribute", "action_item", "Print labels", "due_date", None, "2027-01-05", 1),
            ("ks4", "attribute", "action_item", "Print labels", "status", None, "blocked", 1),
        ]
        for row in claims:
            con.execute(
                "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                "TIMESTAMPTZ '2026-12-18 10:00:00+00')",
                list(row),
            )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, location VARCHAR, "
            "quote VARCHAR, confidence DECIMAL(4,3))"
        )
        observations = [
            ("o09", "r1", "ki1", "a.vtt", "m2", "chars 0-5", "quote", "0.9"),
            ("o10", "r1", "kio", "a.vtt", "m2", "chars 0-3", "Sam", "0.9"),
            ("o11", "r1", "kdue", "a.vtt", "m2", "chars 6-9", "18th", "0.9"),
            ("o12", "r1", "ki2", "a.vtt", "m3", "chars 0-5", "order", "0.9"),
            ("o13", "r1", "kst", "a.vtt", "m3", "chars 6-10", "done", "0.9"),
            ("o14", "r1", "ki3", "a.vtt", "m5", "chars 0-4", "room", "0.9"),
            ("o15", "r1", "ki4", "a.vtt", "m6", "chars 0-6", "labels", "0.9"),
            ("o16", "r1", "kow", "a.vtt", "m6", "chars 7-10", "Ana", "0.9"),
            ("o17", "r1", "kd4", "a.vtt", "m6", "chars 11-14", "Jan", "0.9"),
            ("o18", "r1", "ks4", "a.vtt", "m6", "chars 15-22", "blocked", "0.9"),
        ]
        for row in observations:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))",
                list(row),
            )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, status VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('x2', 'unstable', 'kow', 'open')"
        )
    finally:
        con.close()
    assert not os.path.exists(os.path.join(str(w), ".factpull", "ledger"))
    return str(w)


def _repo_root(tmp_path):
    rr = tmp_path / "repo_root"
    rr.mkdir()
    return str(rr)


def test_ac_report_003_text_report(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    rr = _repo_root(tmp_path)
    capsys.readouterr()
    rc = report_task.main(
        ["report", "--workspace", w], repo_root=rr, now="2026-12-21T12:00:00Z"
    )
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    expected = (
        "Decisions and open action items, 2026-12-15 to 2026-12-21\n\nDecisions (0)\n- none\n\n"
        "Open action items (3, 1 overdue)\n"
        '- Send the quote  owner: Sam  due: 2026-12-18  OVERDUE  NEW\n    "quote" a.vtt [message m2]\n'
        '- Print labels  owner: Ana  due: 2027-01-05  status: blocked  NEW\n    "labels" a.vtt [message m6]\n'
        "    open discrepancies: x2\n"
        '- Book the room  owner: -  due: -\n    "room" a.vtt [message m5]\n'
    )
    assert out == expected


def test_ac_report_003_json_report_until(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    rr = _repo_root(tmp_path)
    capsys.readouterr()
    rc = report_task.main(
        ["report", "--json", "--until", "2026-12-16", "--workspace", w], repo_root=rr
    )
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    data = json.loads(out)
    assert data["since"] == "2026-12-10"
    items = data["action_items"]
    assert [item["name"] for item in items] == ["Send the quote", "Book the room"]
    expected_first = {
        "claim_key": "ki1",
        "name": "Send the quote",
        "date": "2026-12-16",
        "date_source": "said",
        "owner": "Sam",
        "due": "2026-12-18",
        "status": None,
        "overdue": False,
        "new": True,
        "open_discrepancies": [],
        "evidence": [
            {
                "observation_id": "o09",
                "source_id": "a.vtt",
                "message_id": "m2",
                "location": "chars 0-5",
                "quote": "quote",
                "confidence": 0.9,
            }
        ],
        "also_worded_as": [],
    }
    first = items[0]
    assert list(first.keys()) == list(expected_first.keys())
    assert first == expected_first
    assert list(first["evidence"][0].keys()) == list(expected_first["evidence"][0].keys())


def test_ac_report_003_empty_window(tmp_path, capsys):
    w = _build_workspace(tmp_path)
    rr = _repo_root(tmp_path)
    capsys.readouterr()
    rc = report_task.main(
        ["report", "--since", "2026-11-01", "--until", "2026-11-07", "--workspace", w],
        repo_root=rr,
    )
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    assert out == (
        "Decisions and open action items, 2026-11-01 to 2026-11-07\n\nDecisions (0)\n- none\n\n"
        "Open action items (0)\n- none\n"
    )