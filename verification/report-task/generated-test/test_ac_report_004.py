# hotdocs-criterion: sha256:dd90b5c8b38a4fdb1e16a2fc088d3cd57495a6673b5de560f0bf6015f8f3b0ee
import json

import duckdb
import pytest

import report_task


EXTRACTION_RUNS = [
    ("r0", "a.vtt", "h0", "m", "p", "2026-12-10 10:00:00+00"),
    ("r1", "a.vtt", "h1", "m", "p", "2026-12-18 10:00:00+00"),
    ("r2", "b.docx", "h2", "m", "p", "2026-12-19 09:00:00+00"),
]

FIRST_SEEN = "2026-12-18 10:00:00+00"

CLAIMS = [
    ("kd1", "entity", "decision", "Plastic case", None, None, "true", 1, FIRST_SEEN),
    ("ka1", "attribute", "decision", "plastic  case", "colour", None, "yellow", 1, FIRST_SEEN),
    ("kr1", "relationship", "decision", "Plastic case", "decided_by", "Jane", "true", 1, FIRST_SEEN),
    ("kd3", "entity", "decision", "Old idea", None, None, "true", 0, FIRST_SEEN),
    ("kd4", "entity", "decision", "Ship in March", None, None, "true", 1, FIRST_SEEN),
    ("kdue", "attribute", "action_item", "Send the quote", "due_date", None, "2026-12-18", 1, FIRST_SEEN),
]

OBSERVATIONS = [
    ("o00", "r0", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", "0.4"),
    ("o01", "r1", "kd1", "a.vtt", "m1", "chars 0-5", "Plastic", "0.95"),
    ("o02", "r1", "ka1", "a.vtt", "m1", "chars 6-12", "yellow", "0.6"),
    ("o03", "r1", "kr1", "a.vtt", "m1", "chars 13-17", "Jane", "0.62"),
    ("o04", "r1", "kr1", "a.vtt", None, "chars 20-24", "Jane", "0.5"),
    ("o05", "r0", "kd3", "a.vtt", "m1", "chars 30-33", "old", "0.3"),
    ("o07", "r2", "kd4", "b.docx", "m4", "chars 0-5", "March", "0.65"),
    ("o11", "r1", "kdue", "a.vtt", "m2", "chars 6-9", "18th", "0.55"),
]


@pytest.fixture
def workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    db_name = "review_test.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps(db_name) + "\n",
        encoding="utf-8",
    )
    db_path = str(w / db_name)
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.extraction_run (run_id VARCHAR, source_id VARCHAR, "
            "content_hash VARCHAR, model_name VARCHAR, prompt_version VARCHAR, "
            "started_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, first_seen TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, run_id VARCHAR, "
            "claim_key VARCHAR, source_id VARCHAR, message_id VARCHAR, location VARCHAR, "
            "quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, "
            "claim_key VARCHAR, status VARCHAR)"
        )
        for row in EXTRACTION_RUNS:
            con.execute(
                "INSERT INTO main.extraction_run VALUES (?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )
        for row in CLAIMS:
            con.execute(
                "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS TIMESTAMPTZ))",
                list(row),
            )
        for row in OBSERVATIONS:
            con.execute(
                "INSERT INTO main.observation VALUES (?, ?, ?, ?, ?, ?, ?, CAST(? AS DECIMAL(4,3)))",
                list(row),
            )
    finally:
        con.close()
    return str(w)


EXPECTED_TEXT = (
    'kdue  0.55  attribute  action_item "Send the quote" due_date = 2026-12-18\n'
    '  evidence: a.vtt [message m2] 0.55: "18th"\n'
    'ka1  0.60  attribute  decision "plastic  case" colour = yellow\n'
    '  evidence: a.vtt [message m1] 0.60: "yellow"\n'
    'kr1  0.62  relationship  decision "Plastic case" decided_by -> "Jane"\n'
    '  evidence: a.vtt [message m1] 0.62: "Jane"\n'
    '  evidence: a.vtt [chars 20-24] 0.50: "Jane"\n'
    'kd4  0.65  entity  decision "Ship in March"\n'
    '  evidence: b.docx [message m4] 0.65: "March"\n'
    '4 claims to review (best confidence below 0.7)\n'
)


def test_review_default_threshold_text(workspace, capsys):
    rc = report_task.main(["review", "--workspace", workspace])
    out, err = capsys.readouterr()
    assert rc == 0
    assert err == ""
    assert out == EXPECTED_TEXT


def test_review_below_0_6_text(workspace, capsys):
    rc = report_task.main(["review", "--below", "0.6", "--workspace", workspace])
    out, err = capsys.readouterr()
    assert rc == 0
    lines = out.splitlines()
    assert lines
    assert lines[0].startswith("kdue  0.55")
    assert lines[-1] == "1 claim to review (best confidence below 0.6)"


def test_review_json_below_0_58(workspace, capsys):
    rc = report_task.main(["review", "--json", "--below", "0.58", "--workspace", workspace])
    out, err = capsys.readouterr()
    assert rc == 0
    items = [
        {
            "claim_key": "kdue",
            "kind": "attribute",
            "entity_type": "action_item",
            "entity_name": "Send the quote",
            "subject": "due_date",
            "target_name": None,
            "current_value": "2026-12-18",
            "confidence": 0.55,
            "evidence": [
                {
                    "observation_id": "o11",
                    "source_id": "a.vtt",
                    "message_id": "m2",
                    "location": "chars 6-9",
                    "quote": "18th",
                    "confidence": 0.55,
                }
            ],
        }
    ]
    assert out == json.dumps(items, ensure_ascii=False, indent=2) + "\n"
    parsed = json.loads(out)
    assert list(parsed[0].keys()) == list(items[0].keys())
    assert list(parsed[0]["evidence"][0].keys()) == list(items[0]["evidence"][0].keys())


def test_review_below_0_5_none(workspace, capsys):
    rc = report_task.main(["review", "--below", "0.5", "--workspace", workspace])
    out, err = capsys.readouterr()
    assert rc == 0
    assert out == "0 claims to review (best confidence below 0.5)\n"