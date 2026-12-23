# hotdocs-criterion: sha256:ddd80c0fd0517a3ffb1306583bb6070d5f8d891538835b3a95ba72c17233c2f6
import json
import os

import duckdb
import pytest

import report_task


def _build_db(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, content_hash VARCHAR, "
            "model_name VARCHAR, prompt_version VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.message (message_id VARCHAR, conversation_id VARCHAR, sent_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.conversation (conversation_id VARCHAR, started_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, claim_key VARCHAR, "
            "source_id VARCHAR, message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR)"
        )

        runs = [
            ("r0", "a.vtt", "h0", "m", "p", "2026-12-10 10:00:00+00"),
            ("r1", "a.vtt", "h1", "m", "p", "2026-12-18 10:00:00+00"),
            ("r2", "b.docx", "h2", "m", "p", "2026-12-19 09:00:00+00"),
        ]
        for r in runs:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))", list(r)
            )

        messages = [
            ("m0", "c1", "2026-12-01 09:00:00+00"),
            ("m1", "c1", "2026-12-16 09:00:00+00"),
            ("m4", "c2", None),
        ]
        for m in messages:
            con.execute("INSERT INTO main.message VALUES (?, ?, CAST(? AS TIMESTAMPTZ))", list(m))

        convs = [("c1", "2026-12-01 08:00:00+00"), ("c2", None)]
        for c in convs:
            con.execute("INSERT INTO main.conversation VALUES (?, CAST(? AS TIMESTAMPTZ))", list(c))

        default_seen = "2026-12-18 10:00:00+00"
        claims = [
            ("kd1", "entity", "decision", "Plastic case", None, None, "true", 1, default_seen),
            ("ka1", "attribute", "decision", "plastic  case", "colour", None, "yellow", 1, default_seen),
            ("kr1", "relationship", "decision", "Plastic case", "decided_by", "Jane", "true", 1, default_seen),
            ("kd2", "entity", "decision", "Rubber case", None, None, "true", 1, default_seen),
            ("ks", "relationship", "decision", "Plastic case", "supersedes", "rubber case", "true", 1, default_seen),
            ("kd3", "entity", "decision", "Old idea", None, None, "true", 0, default_seen),
            ("kd4", "entity", "decision", "Ship in March", None, None, "true", 1, "2026-12-19 09:00:00+00"),
            ("kd5", "entity", "decision", "Kickoff venue", None, None, "true", 1, default_seen),
        ]
        for c in claims:
            con.execute(
                "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))", list(c)
            )

        observations = [
            ("o00", "r0", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", "0.4"),
            ("o01", "r1", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", "0.95"),
            ("o02", "r1", "ka1", "a.vtt", "m1", "chars 6-12", "yellow", "0.6"),
            ("o03", "r1", "kr1", "a.vtt", "m1", "chars 13-17", "Jane", "0.9"),
            ("o04", "r1", "kd2", "a.vtt", "m1", "chars 18-24", "rubber", "0.9"),
            ("o05", "r1", "ks", "a.vtt", "m1", "chars 25-28", "not", "0.9"),
            ("o07", "r2", "kd4", "b.docx", "m4", "chars 0-5", "March", "0.65"),
            ("o08", "r1", "kd5", "a.vtt", "m0", "chars 0-7", "Kickoff", "0.9"),
        ]
        for o in observations:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))", list(o)
            )

        discrepancies = [
            ("x1", "value_conflict", "ka1", "open"),
            ("x3", "unstable", "kd4", "open"),
            ("x4", "unstable", "kd1", "resolved"),
        ]
        for d in discrepancies:
            con.execute("INSERT INTO main.discrepancy VALUES (?, ?, ?, ?)", list(d))
    finally:
        con.close()


def _write_ledger(ledger_dir):
    os.makedirs(ledger_dir, exist_ok=True)
    events = [
        {"event_id": "e1", "at": "2026-12-20T10:00:00Z", "discrepancy_id": "x3", "action": "accepted",
         "actor": "person:jane", "note": None, "value": None, "fingerprint": None},
        {"event_id": "e2", "at": "2026-12-20T11:00:00Z", "discrepancy_id": "x4", "action": "reopened",
         "actor": "person:jane", "note": None, "value": None, "fingerprint": None},
    ]
    with open(os.path.join(ledger_dir, "audit.jsonl"), "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    with open(w / "factpull.toml", "w", encoding="utf-8") as f:
        f.write("[output]\n" + "target = \"duckdb\"\n" + "duckdb_path = \"facts.duckdb\"\n")
    _build_db(str(w / "facts.duckdb"))
    _write_ledger(str(w / ".factpull" / "ledger"))
    return str(w)


def test_ac_report_002_text(workspace, capsys):
    rc = report_task.main(["report", "--workspace", workspace], now="2026-12-21T12:00:00Z")
    captured = capsys.readouterr()
    assert rc == 0
    assert captured.err == ""
    expected = (
        'Decisions and open action items, 2026-12-15 to 2026-12-21\n\nDecisions (2)\n'
        '- 2026-12-16  Plastic case (colour: yellow), decided by Jane\n    "Plastic" a.vtt [message m1]\n'
        '    open discrepancies: x1, x4\n- 2026-12-19 (first read)  Ship in March\n    "March" b.docx [message m4]\n'
        '\nOpen action items (0)\n- none\n'
    )
    assert captured.out == expected


def test_ac_report_002_json(workspace, capsys):
    rc = report_task.main(["report", "--json", "--since", "2026-12-01", "--workspace", workspace])
    captured = capsys.readouterr()
    assert rc == 0
    data = json.loads(captured.out)
    assert list(data.keys()) == ["since", "until", "decisions", "action_items"]
    assert data["since"] == "2026-12-01"
    assert data["until"] == "2026-12-07"
    assert data["action_items"] == []
    assert len(data["decisions"]) == 1
    decision = data["decisions"][0]
    expected = {
        "claim_key": "kd5",
        "name": "Kickoff venue",
        "date": "2026-12-01",
        "date_source": "said",
        "attributes": [],
        "decided_by": [],
        "open_discrepancies": [],
        "evidence": [
            {
                "observation_id": "o08",
                "source_id": "a.vtt",
                "message_id": "m0",
                "location": "chars 0-7",
                "quote": "Kickoff",
                "confidence": 0.9,
            }
        ],
        "also_worded_as": [],
    }
    assert decision == expected
    assert list(decision.keys()) == list(expected.keys())
    assert list(decision["evidence"][0].keys()) == list(expected["evidence"][0].keys())
    assert isinstance(decision["evidence"][0]["confidence"], float)
    assert captured.out == json.dumps(json.loads(captured.out), ensure_ascii=False, indent=2) + "\n"