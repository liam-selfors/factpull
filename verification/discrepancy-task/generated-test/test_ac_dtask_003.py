# hotdocs-criterion: sha256:cf41ea08590ef149d70540b6c59896f2b8b179c281dd80f22d46dcd45834bd93
import json

import duckdb
import pytest

import discrepancy_task


EVIDENCE_KEYS = ["observation_id", "source_id", "message_id", "location", "quote", "confidence"]
ITEM_KEYS = [
    "discrepancy_id",
    "kind",
    "status",
    "claim_key",
    "entity_type",
    "entity_name",
    "subject",
    "target_name",
    "current_value",
    "values",
    "source_ids",
    "suggested_check",
    "opened_at",
    "support",
    "runs",
    "evidence",
]


def build_database(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE main.claim ("
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES "
            "('k1', 'attribute', 'decision', 'Case', 'material', NULL, 'plastic', 2, 2), "
            "('k2', 'entity', 'risk', 'Yellow', NULL, NULL, 'true', 1, 2)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy ("
            "discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt, b.docx', "
            "'Values differ.', TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', "
            "'Seen in 1 of 2 passes.', TIMESTAMPTZ '2026-12-20 09:00:00+00'), "
            "('d3', 'superseded', 'k1', 'accepted', 'plastic / rubber', 'a.vtt', "
            "'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation ("
            "observation_id VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "INSERT INTO main.observation VALUES "
            "('o1', 'a.vtt', 'a.vtt#3', 'chars 0-7', 'Plastic.', 0.9), "
            "('o2', 'b.docx', NULL, 'chars 5-11', 'rubber', 0.8), "
            "('o3', 'a.vtt', 'a.vtt#9', 'chars 9-15', 'yellow', 0.6)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation ("
            "discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.discrepancy_observation VALUES "
            "('d1', 'o2'), ('d1', 'o1'), ('d2', 'o3'), ('d3', 'o1')"
        )
    finally:
        con.close()


def read_opened_at(path, discrepancy_id):
    con = duckdb.connect(path, read_only=True)
    try:
        row = con.execute(
            "SELECT opened_at FROM main.discrepancy WHERE discrepancy_id = ?",
            [discrepancy_id],
        ).fetchone()
    finally:
        con.close()
    return row[0]


@pytest.fixture
def setup(tmp_path):
    workspace = tmp_path / "w"
    workspace.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    db_path = workspace / "facts.duckdb"
    (workspace / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps("facts.duckdb") + "\n",
        encoding="utf-8",
    )
    build_database(str(db_path))
    assert not (workspace / ".factpull" / "ledger").exists()
    return str(workspace), str(repo_root), str(db_path)


def test_json_kind_value_conflict_lists_exact_item(setup, capsys):
    workspace, repo_root, db_path = setup
    opened_at = read_opened_at(db_path, "d1")
    capsys.readouterr()

    rc = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "value_conflict", "--workspace", workspace],
        repo_root=repo_root,
    )
    out = capsys.readouterr().out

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
                },
                {
                    "observation_id": "o2",
                    "source_id": "b.docx",
                    "message_id": None,
                    "location": "chars 5-11",
                    "quote": "rubber",
                    "confidence": 0.8,
                },
            ],
        }
    ]

    assert rc == 0
    assert out == json.dumps(items, ensure_ascii=False, indent=2) + "\n"

    parsed = json.loads(out)
    assert len(parsed) == 1
    assert list(parsed[0].keys()) == ITEM_KEYS
    assert len(parsed[0]["evidence"]) == 2
    for evidence in parsed[0]["evidence"]:
        assert list(evidence.keys()) == EVIDENCE_KEYS


def test_json_kind_dropped_prints_empty_list(setup, capsys):
    workspace, repo_root, _db_path = setup
    capsys.readouterr()

    rc = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "dropped", "--workspace", workspace],
        repo_root=repo_root,
    )
    out = capsys.readouterr().out

    assert out == "[]\n"
    assert rc == 0