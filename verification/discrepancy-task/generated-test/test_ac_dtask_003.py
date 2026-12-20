# hotdocs-criterion: sha256:e966a622b6dad3b06b3939b54f6a176ab64a1d4aaca7e5f33b685cf15a905cc8
import json
from pathlib import Path

import duckdb

import discrepancy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    gen = next(p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _build_workspace(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps("test.duckdb") + "\n",
        encoding="utf-8",
    )
    db_path = str(w / "test.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "CREATE TABLE main.claim (claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, "
            "entity_name VARCHAR, subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.executemany(
            "INSERT INTO main.claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ["k1", "attribute", "decision", "Case", "material", None, "plastic", 2, 2],
                ["k2", "entity", "risk", "Yellow", None, None, "true", 1, 2],
            ],
        )
        con.execute(
            "CREATE TABLE main.discrepancy (discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, "
            "status VARCHAR, observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt, b.docx', "
            "'Values differ.', TIMESTAMPTZ '2026-12-20 10:00:00+00'), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', 'Seen in 1 of 2 passes.', "
            "TIMESTAMPTZ '2026-12-20 09:00:00+00'), "
            "('d3', 'superseded', 'k1', 'accepted', 'plastic / rubber', 'a.vtt', 'Confirm.', NULL)"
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

    ro = duckdb.connect(db_path, read_only=True)
    try:
        opened_at = ro.execute(
            "SELECT opened_at FROM main.discrepancy WHERE discrepancy_id = 'd1'"
        ).fetchone()[0]
    finally:
        ro.close()
    return w, opened_at


def test_ac_dtask_003_json_kind_filter(tmp_path, capsys):
    w, opened_at = _build_workspace(tmp_path)
    assert not (w / ".factpull" / "ledger").exists()
    repo_root = _repo_root()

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

    capsys.readouterr()
    rc = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "value_conflict", "--workspace", str(w)],
        repo_root=repo_root,
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert out == json.dumps(items, ensure_ascii=False, indent=2) + "\n"

    parsed = json.loads(out)
    assert list(parsed[0].keys()) == list(items[0].keys())
    for got, want in zip(parsed[0]["evidence"], items[0]["evidence"]):
        assert list(got.keys()) == list(want.keys())

    rc2 = discrepancy_task.main(
        ["discrepancies", "--json", "--kind", "dropped", "--workspace", str(w)],
        repo_root=repo_root,
    )
    out2 = capsys.readouterr().out
    assert out2 == "[]\n"