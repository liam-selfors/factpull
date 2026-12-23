# hotdocs-criterion: sha256:632d54896b8c0c74a405858b597a767216f89f808fc89db2feb1c6c1781082cc
import json
import os

import duckdb

import report_task


def _build_db(db_path):
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
            "model_name VARCHAR, prompt_version VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            ["r1", "a.vtt", "h1", "m", "p", "2026-12-18 10:00:00+00"],
        )

        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, sent_at TIMESTAMPTZ)"
        )
        for mid, cid, sent in [
            ("m2", "c1", "2026-12-16 09:05:00+00"),
            ("m3", "c1", "2026-12-16 09:10:00+00"),
            ("m5", "c1", None),
            ("m6", "c1", "2026-12-17 09:00:00+00"),
        ]:
            con.execute(
                "INSERT INTO main.message VALUES (?, ?, CAST(? AS TIMESTAMPTZ))",
                [mid, cid, sent],
            )

        con.execute(
            "CREATE TABLE main.conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.conversation VALUES (?, CAST(? AS TIMESTAMPTZ))",
            ["c1", "2026-12-01 08:00:00+00"],
        )

        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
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
                "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row) + ["2026-12-18 10:00:00+00"],
            )

        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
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
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES (?, ?, ?, ?)",
            ["x2", "unstable", "kow", "open"],
        )
    finally:
        con.close()


def _workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + repr("f.duckdb") + "\n", encoding="utf-8"
    )
    _build_db(str(w / "f.duckdb"))
    assert not os.path.exists(os.path.join(str(w), ".factpull", "ledger"))
    return str(w)


def test_ac_report_003(tmp_path, capsys):
    w = _workspace(tmp_path)

    # Default window ending at now
    rc = report_task.main(["report", "--workspace", w], now="2026-12-21T12:00:00Z")
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    expected = (
        'Decisions and open action items, 2026-12-15 to 2026-12-21\n\nDecisions (0)\n- none\n\n'
        'Open action items (3, 1 overdue)\n'
        '- Send the quote  owner: Sam  due: 2026-12-18  OVERDUE  NEW\n    "quote" a.vtt [message m2]\n'
        '- Print labels  owner: Ana  due: 2027-01-05  status: blocked  NEW\n    "labels" a.vtt [message m6]\n'
        '    open discrepancies: x2\n'
        '- Book the room  owner: -  due: -\n    "room" a.vtt [message m5]\n'
    )
    assert out == expected

    # JSON with only --until
    rc = report_task.main(["report", "--json", "--until", "2026-12-16", "--workspace", w])
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    data = json.loads(out)
    assert data["since"] == "2026-12-10"
    items = data["action_items"]
    assert [it["name"] for it in items] == ["Send the quote", "Book the room"]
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
    assert list(first["evidence"][0].keys()) == list(expected_first["evidence"][0].keys())
    assert first == expected_first

    # Window before every item
    rc = report_task.main(
        ["report", "--since", "2026-11-01", "--until", "2026-11-07", "--workspace", w]
    )
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    assert out == (
        'Decisions and open action items, 2026-11-01 to 2026-11-07\n\nDecisions (0)\n- none\n\n'
        'Open action items (0)\n- none\n'
    )