# hotdocs-criterion: sha256:102feddacd9b1a44954ac1a8618f8d79f41d1023a1beb869d22493cf8f67f8bc
"""AC-DTASK-003: `discrepancies --json --kind` lists the matching rows as JSON."""

import json

import duckdb
import pytest

import discrepancy_task


def _make_workspace(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = w / "factpull.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ["k1", "attribute", "decision", "Case", "material", None, "plastic", 2, 2],
        )
        con.execute(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ["k2", "entity", "risk", "Yellow", None, None, "true", 1, 2],
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d1', 'value_conflict', 'k1', 'open', "
            "'plastic / rubber', 'a.vtt, b.docx', 'Values differ.', "
            "TIMESTAMPTZ '2026-12-20 10:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d2', 'unstable', 'k2', 'open', "
            "'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 09:00:00+00')"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES ('d3', 'superseded', 'k1', 'accepted', "
            "'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation (observation_id VARCHAR, source_id VARCHAR, "
            "message_id VARCHAR, location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "INSERT INTO main.observation VALUES "
            "('o1', 'a.vtt', 'a.vtt#3', 'chars 0-7', 'Plastic.', 0.9), "
            "('o2', 'b.docx', NULL, 'chars 5-11', 'rubber', 0.8), "
            "('o3', 'a.vtt', 'a.vtt#9', 'chars 9-15', 'yellow', 0.6)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation (discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.discrepancy_observation VALUES "
            "('d1', 'o2'), ('d1', 'o1'), ('d2', 'o3'), ('d3', 'o1')"
        )
    finally:
        con.close()
    return w, db_path


def _read_opened_at(db_path, discrepancy_id):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute(
            "SELECT opened_at FROM main.discrepancy WHERE discrepancy_id = ?",
            [discrepancy_id],
        ).fetchone()[0]
    finally:
        con.close()


def test_discrepancies_json_kind_filter(tmp_path, capsys):
    w, db_path = _make_workspace(tmp_path)
    assert not (w / ".factpull" / "ledger").exists()

    opened_at = _read_opened_at(db_path, "d1")

    code = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "value_conflict", "--workspace", str(w)]
    )
    out = capsys.readouterr().out
    assert code == 0

    items = [
        {
            "discrepancy_id": "d1",
            "kind": "value_conflict",
            "status": "open",
            "claim_key": "k1",
            "entity_type": "decision",
            "entity_name": "Case",
            "subject": "material",
            "target_name": None,
            "current_value": "plastic",
            "values": ["plastic", "rubber"],
            "source_ids": ["a.vtt", "b.docx"],
            "suggested_check": "Values differ.",
            "opened_at": opened_at.isoformat(),
            "support": 2,
            "runs": 2,
            "evidence": [
                {
                    "observation_id": "o1",
                    "source_id": "a.vtt",
                    "message_id": "a.vtt#3",
                    "location": "chars 0-7",
                    "quote": "Plastic.",
                    "confidence": 0.9,
                    "entered_by": None,
                },
                {
                    "observation_id": "o2",
                    "source_id": "b.docx",
                    "message_id": None,
                    "location": "chars 5-11",
                    "quote": "rubber",
                    "confidence": 0.8,
                    "entered_by": None,
                },
            ],
        }
    ]
    expected = json.dumps(items, ensure_ascii=False, indent=2) + "\n"
    assert out == expected

    # Key order: exact string equality above already checks it; check explicitly too.
    parsed = json.loads(out)
    assert list(parsed[0].keys()) == list(items[0].keys())
    for got, want in zip(parsed[0]["evidence"], items[0]["evidence"]):
        assert list(got.keys()) == list(want.keys())


def test_discrepancies_json_kind_with_no_rows(tmp_path, capsys):
    w, _ = _make_workspace(tmp_path)

    code = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "dropped", "--workspace", str(w)]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert out == "[]\n"